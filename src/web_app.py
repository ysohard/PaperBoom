"""
PaperBoom Web App

Lightweight FastAPI interface for:
- arXiv search + filtering
- Zotero import
- Qwen-based AI reading report generation
"""

import os
from datetime import datetime
from typing import List, Optional, Dict, Any
import re

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from src.search import ArXivSearch
from src.filter import PaperFilter, FilterConfig
from src.zotero_client import ZoteroClient, ZoteroConfig
from src.organizer import PaperOrganizer, OrganizationConfig
from src.ai_reader import AIPaperReader, AIReaderConfig


load_dotenv()
app = FastAPI(title="PaperBoom Web", version="0.1.0")


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    limit: int = 50
    min_relevance: float = 0.3
    recent_days: Optional[int] = None
    exclude: List[str] = Field(default_factory=list)


class ImportRequest(SearchRequest):
    collection: Optional[str] = None
    no_organize: bool = False


class ReadRequest(SearchRequest):
    top_k: int = 5
    focus: Optional[str] = None
    language: str = "zh-CN"


class CollectionBriefRequest(BaseModel):
    collection_name: str = Field(..., min_length=1)
    top_k: int = 0
    focus: Optional[str] = None
    language: str = "zh-CN"


class CollectionDeepDiveRequest(BaseModel):
    collection_name: str = Field(..., min_length=1)
    selectors: str = Field(..., min_length=1)
    focus: Optional[str] = None
    language: str = "zh-CN"


def _save_ai_report(content: str, keywords: List[str], output_path: str) -> str:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"paperboom_ai_read_{'_'.join(keywords)}_{timestamp}.md"
    safe_filename = filename.replace(" ", "_").replace("/", "_").replace("\\", "_")
    filepath = os.path.join(output_path, safe_filename)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write("# PaperBoom AI Reading Report\n\n")
        f.write(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        f.write(f"**Keywords:** {', '.join(keywords)}\n\n")
        f.write(content)
    return filepath


def _search_and_filter(payload: SearchRequest) -> List[Dict[str, Any]]:
    searcher = ArXivSearch(max_results=payload.limit)
    if payload.recent_days:
        papers = searcher.search_recent(payload.query, days=payload.recent_days, max_results=payload.limit)
    else:
        papers = searcher.search(payload.query, max_results=payload.limit)

    if not papers:
        return []

    keywords = payload.query.split()
    filterer = PaperFilter(
        FilterConfig(
            keywords=keywords,
            exclude_keywords=payload.exclude or None,
            min_relevance=payload.min_relevance
        )
    )
    filtered = filterer.filter(papers, keywords=keywords)
    if payload.exclude:
        filtered = filterer.exclude_papers(filtered, payload.exclude)
    return filtered


def _extract_arxiv_id_from_item(item_data: Dict[str, Any]) -> Optional[str]:
    extra = item_data.get("extra", "") or ""
    marker = "arXiv:"
    if marker in extra:
        tail = extra.split(marker, 1)[1].strip().splitlines()[0].strip()
        return tail or None
    url = (item_data.get("url") or "").strip()
    m = re.search(r"/abs/([0-9]{4}\.[0-9]{4,5}(?:v[0-9]+)?)", url)
    if m:
        return m.group(1)
    return None


def _zotero_item_to_paper(item: Dict[str, Any], rank: int) -> Dict[str, Any]:
    data = item.get("data", {})
    creators = data.get("creators", []) or []
    authors: List[str] = []
    for c in creators:
        first = (c.get("firstName") or "").strip()
        last = (c.get("lastName") or "").strip()
        full = f"{first} {last}".strip()
        if full:
            authors.append(full)

    arxiv_id = _extract_arxiv_id_from_item(data) or ""
    url = data.get("url") or (f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else "")
    pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf" if arxiv_id else ""

    return {
        "rank": rank,
        "title": data.get("title", ""),
        "abstract": data.get("abstractNote", ""),
        "authors": authors,
        "author_count": len(authors),
        "arxiv_id": arxiv_id,
        "arxiv_url": url,
        "pdf_url": pdf_url,
        "published": data.get("date", ""),
        "categories": [],
        "primary_category": None,
    }


def _match_selected_papers(papers: List[Dict[str, Any]], selectors: str) -> List[Dict[str, Any]]:
    tokens = [x.strip() for x in selectors.split(",") if x.strip()]
    if not tokens:
        return []

    selected: List[Dict[str, Any]] = []
    for p in papers:
        title = (p.get("title") or "").lower()
        arxiv_id = (p.get("arxiv_id") or "").lower()
        if any(t.lower() in title or t.lower() == arxiv_id for t in tokens):
            selected.append(p)
    return selected


@app.get("/", response_class=HTMLResponse)
def home() -> str:
    return """
<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>PaperBoom Web</title>
  <style>
    :root{
      --bg:#f5f7fb;--card:#ffffff;--text:#111827;--muted:#6b7280;--accent:#0f766e;--line:#dbe1ea;
    }
    body{margin:0;background:linear-gradient(120deg,#eef4ff,#f8fffc);font-family:"Segoe UI",system-ui,sans-serif;color:var(--text);}
    .wrap{max-width:1080px;margin:24px auto;padding:0 16px;}
    .card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px;box-shadow:0 8px 24px rgba(0,0,0,.04);}
    h1{margin:0 0 12px;font-size:24px;}
    .grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;}
    .field{display:flex;flex-direction:column;gap:6px;}
    .field label{font-size:13px;font-weight:700;color:#374151;}
    .field small{font-size:12px;color:#6b7280;line-height:1.35;}
    input,select,button{width:100%;padding:10px;border-radius:10px;border:1px solid #cbd5e1;font-size:14px;box-sizing:border-box;}
    button{background:var(--accent);color:#fff;border:none;font-weight:600;cursor:pointer;}
    button:hover{filter:brightness(.97);}
    .row{display:flex;gap:10px;margin-top:10px;}
    .result{margin-top:14px;white-space:pre-wrap;background:#0b1220;color:#d1e7ff;padding:12px;border-radius:10px;max-height:420px;overflow:auto;font-family:Consolas,monospace;font-size:13px;}
    .meta{color:var(--muted);font-size:13px;}
    @media(max-width:900px){.grid{grid-template-columns:repeat(2,minmax(0,1fr));}}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="card">
      <h1>PaperBoom Web App</h1>
      <div class="meta">两阶段流程：第一阶段先按文件夹生成“创新点简报”；第二阶段再按你指定的论文做“全文精读”。</div>
      <div class="meta" style="margin-top:6px;">AI 报告默认导出到项目内 <code>reports/</code> 目录，接口会返回绝对路径。</div>
      <div class="grid" style="margin-top:12px;">
        <div class="field">
          <label>检索词 `query`</label>
          <input id="query" placeholder="关键词，例如 EEG sleep" value="EEG sleep" />
          <small>定义研究主题，建议 2-5 个核心词。</small>
        </div>
        <div class="field">
          <label>检索数量 `limit`</label>
          <input id="limit" type="number" value="30" min="1" max="200" />
          <small>从 arXiv 拉取的候选论文上限。越大越慢。</small>
        </div>
        <div class="field">
          <label>相关度阈值 `min_relevance`</label>
          <input id="relevance" type="number" value="0.3" step="0.1" min="0" max="1" />
          <small>0-1 之间，值越高过滤越严格。</small>
        </div>
        <div class="field">
          <label>最近天数 `recent_days`</label>
          <input id="recentDays" type="number" value="" placeholder="可空" min="1" />
          <small>仅保留最近 N 天论文；留空表示不过滤时间。</small>
        </div>
        <div class="field">
          <label>排除词 `exclude`</label>
          <input id="exclude" placeholder="排除词，逗号分隔" />
          <small>用于去掉不希望出现的方向，如 survey, review。</small>
        </div>
        <div class="field">
          <label>精读篇数 `top_k`</label>
          <input id="topk" type="number" value="5" min="0" max="200" />
          <small>进入全文精读/简报的论文数。建议 3-8；填 0 表示“全部”。</small>
        </div>
        <div class="field">
          <label>关注维度 `focus`</label>
          <input id="focus" placeholder="阅读关注点（可空）" />
          <small>可写“创新点、贡献、实验、局限、复现步骤”等。</small>
        </div>
        <div class="field">
          <label>输出语言 `language`</label>
          <select id="lang"><option value="zh-CN">中文</option><option value="en">English</option></select>
          <small>控制 AI 报告语言。</small>
        </div>
        <div class="field">
          <label>导入集合名 `collection`</label>
          <input id="importCollection" placeholder="可空；留空=检索词" />
          <small>导入 Zotero 时使用的文件夹名。留空则自动使用检索词。</small>
        </div>
        <div class="field">
          <label>简报来源文件夹 `collection_name`</label>
          <input id="briefCollection" placeholder="例如 EEG Graph" />
          <small>从指定 Zotero 文件夹提取条目并生成 AI 简报。</small>
        </div>
        <div class="field">
          <label>精读指定论文 `selectors`</label>
          <input id="deepSelectors" placeholder="逗号分隔：arXiv ID 或标题关键词" />
          <small>第二阶段使用：例如 `2603.23582v2, sleep2vec`。</small>
        </div>
      </div>
      <div class="row">
        <button onclick="doSearch()">仅检索</button>
        <button onclick="doImport()">检索并导入 Zotero</button>
        <button onclick="doRead()">生成 AI 阅读报告</button>
        <button onclick="doCollectionBrief()">按文件夹生成 AI 简报</button>
        <button onclick="doCollectionDeepDive()">按指定论文生成精读报告</button>
      </div>
      <div id="result" class="result">准备就绪。</div>
    </div>
  </div>
<script>
  function basePayload(){
    const recent = document.getElementById('recentDays').value;
    return {
      query: document.getElementById('query').value.trim(),
      limit: Number(document.getElementById('limit').value || 30),
      min_relevance: Number(document.getElementById('relevance').value || 0.3),
      recent_days: recent ? Number(recent) : null,
      exclude: (document.getElementById('exclude').value || '').split(',').map(x => x.trim()).filter(Boolean)
    };
  }
  function show(x){ document.getElementById('result').textContent = typeof x === 'string' ? x : JSON.stringify(x, null, 2); }
  async function post(url, payload){
    show('处理中，请稍候...');
    const r = await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const data = await r.json();
    if(!r.ok){ throw new Error(data.detail || JSON.stringify(data)); }
    return data;
  }
  async function doSearch(){ try{ show(await post('/api/search', basePayload())); } catch(e){ show('错误: '+e.message); } }
  async function doImport(){ try{
    const p = basePayload(); p.collection = (document.getElementById('importCollection').value || '').trim() || null; p.no_organize = false;
    show(await post('/api/import', p));
  } catch(e){ show('错误: '+e.message); } }
  async function doRead(){ try{
    const p = basePayload(); p.top_k = Number(document.getElementById('topk').value || 5); p.focus = document.getElementById('focus').value || null; p.language = document.getElementById('lang').value;
    show(await post('/api/read', p));
  } catch(e){ show('错误: '+e.message); } }
  async function doCollectionBrief(){ try{
    const name = (document.getElementById('briefCollection').value || '').trim();
    if(!name){ throw new Error('请先填写“简报来源文件夹”'); }
    const p = { collection_name: name, top_k: Number(document.getElementById('topk').value || 0), focus: document.getElementById('focus').value || null, language: document.getElementById('lang').value };
    show(await post('/api/read-from-collection', p));
  } catch(e){ show('错误: '+e.message); } }
  async function doCollectionDeepDive(){ try{
    const name = (document.getElementById('briefCollection').value || '').trim();
    const selectors = (document.getElementById('deepSelectors').value || '').trim();
    if(!name){ throw new Error('请先填写“简报来源文件夹”'); }
    if(!selectors){ throw new Error('请先填写“精读指定论文”'); }
    const p = { collection_name: name, selectors, focus: document.getElementById('focus').value || null, language: document.getElementById('lang').value };
    show(await post('/api/deepdive-from-collection', p));
  } catch(e){ show('错误: '+e.message); } }
</script>
</body>
</html>
"""


@app.post("/api/search")
def api_search(payload: SearchRequest) -> Dict[str, Any]:
    papers = _search_and_filter(payload)
    return {
        "query": payload.query,
        "count": len(papers),
        "papers": [
            {
                "title": p.get("title"),
                "arxiv_id": p.get("arxiv_id"),
                "published": p.get("published"),
                "relevance_score": p.get("relevance_score"),
                "arxiv_url": p.get("arxiv_url"),
            }
            for p in papers
        ]
    }


@app.post("/api/import")
def api_import(payload: ImportRequest) -> Dict[str, Any]:
    papers = _search_and_filter(payload)
    if not papers:
        return {"query": payload.query, "imported": 0, "message": "No papers found after filtering."}

    try:
        zotero = ZoteroClient(
            ZoteroConfig(
                api_key=os.getenv("ZOTERO_API_KEY"),
                user_id=os.getenv("ZOTERO_USER_ID"),
                default_collection=payload.collection or "PaperBoom"
            )
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Keep collection naming simple: default to the exact query text.
    collection_name = (payload.collection or payload.query).strip()
    collection_key = zotero.get_or_create_collection(collection_name)

    organizer = None
    if not payload.no_organize:
        organizer = PaperOrganizer(
            OrganizationConfig(
                auto_categorize=True,
                auto_tag=True,
                check_duplicates=True,
                categories_config_path=os.path.join(os.path.dirname(__file__), "..", "config", "categories.yaml"),
                tags_config_path=os.path.join(os.path.dirname(__file__), "..", "config", "tags.yaml")
            )
        )

    existing_papers = []
    success = 0
    duplicates = 0
    failed = 0

    for paper in papers:
        target_collection_key = collection_key
        if organizer:
            org = organizer.organize_paper(paper, existing_papers)
            if org.get("is_duplicate"):
                duplicates += 1
                continue
        if zotero.check_duplicate(paper, fields=['doi', 'arxiv_id', 'title']):
            duplicates += 1
            continue
        result = zotero.create_item(paper, target_collection_key)
        if result.get("success"):
            success += 1
        else:
            failed += 1
        existing_papers.append(paper)

    return {
        "query": payload.query,
        "collection": collection_name,
        "total": len(papers),
        "imported": success,
        "duplicates": duplicates,
        "failed": failed
    }


@app.post("/api/read")
def api_read(payload: ReadRequest) -> Dict[str, Any]:
    papers = _search_and_filter(payload)
    if not papers:
        return {"query": payload.query, "message": "No papers found after filtering."}

    selected = papers[:max(1, payload.top_k)]
    try:
        reader = AIPaperReader(
            AIReaderConfig(
                api_key=os.getenv("QWEN_API_KEY"),
                base_url=os.getenv("QWEN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
                model=os.getenv("QWEN_MODEL", "qwen3.5-plus"),
                timeout_seconds=int(os.getenv("QWEN_TIMEOUT_SECONDS", "300"))
            )
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    try:
        report = reader.analyze_papers_fulltext(
            selected,
            user_query=payload.query,
            focus=payload.focus,
            output_language=payload.language
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI reading failed: {e}")

    report_dir = os.path.join(os.path.dirname(__file__), "..", "reports")
    os.makedirs(report_dir, exist_ok=True)
    report_path = _save_ai_report(report, payload.query.split(), report_dir)

    return {
        "query": payload.query,
        "selected_for_reading": len(selected),
        "report_path": os.path.abspath(report_path),
        "preview": report[:1200]
    }


@app.post("/api/read-from-collection")
def api_read_from_collection(payload: CollectionBriefRequest) -> Dict[str, Any]:
    try:
        zotero = ZoteroClient(
            ZoteroConfig(
                api_key=os.getenv("ZOTERO_API_KEY"),
                user_id=os.getenv("ZOTERO_USER_ID"),
            )
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    collection = zotero.get_collection_by_name(payload.collection_name)
    if not collection:
        raise HTTPException(status_code=404, detail=f"Collection not found: {payload.collection_name}")

    item_limit = payload.top_k if payload.top_k and payload.top_k > 0 else 2000
    items = zotero.get_collection_items(collection.get("key"), limit=item_limit)
    if not items:
        raise HTTPException(status_code=404, detail=f"No items found in collection: {payload.collection_name}")

    papers = [_zotero_item_to_paper(item, idx + 1) for idx, item in enumerate(items)]
    papers = [p for p in papers if p.get("title")]
    if not papers:
        raise HTTPException(status_code=404, detail="Collection items are missing paper metadata.")

    # Collection brief uses abstract-level summarization for speed.
    try:
        reader = AIPaperReader(
            AIReaderConfig(
                api_key=os.getenv("QWEN_API_KEY"),
                base_url=os.getenv("QWEN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
                model=os.getenv("QWEN_MODEL", "qwen3.5-plus"),
                timeout_seconds=int(os.getenv("QWEN_TIMEOUT_SECONDS", "300"))
            )
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    focus_text = payload.focus or "每篇论文的核心创新点、核心贡献、简要介绍"
    try:
        report = reader.analyze_papers(
            papers,
            user_query=f"Zotero文件夹简报: {payload.collection_name}",
            focus=focus_text,
            output_language=payload.language
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI brief failed: {e}")

    report_dir = os.path.join(os.path.dirname(__file__), "..", "reports")
    os.makedirs(report_dir, exist_ok=True)
    report_path = _save_ai_report(report, [payload.collection_name, "overview"], report_dir)

    return {
        "collection_name": payload.collection_name,
        "items_used": len(papers),
        "report_path": os.path.abspath(report_path),
        "preview": report[:1200]
    }
