"""
PaperBoom Web App (clean implementation)
"""

import os
import re
import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from fastapi.responses import JSONResponse
from fastapi import Request

from src.ai_reader_v2 import AIReaderConfig, AIPaperReader
from src.filter import FilterConfig, PaperFilter
from src.organizer import OrganizationConfig, PaperOrganizer
from src.search import ArXivSearch
from src.zotero_client import ZoteroClient, ZoteroConfig


load_dotenv()
app = FastAPI(title="PaperBoom Web", version="0.2.0")


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"detail": f"Internal Server Error: {str(exc)}"},
    )


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    limit: int = 50
    min_relevance: float = 0.3
    recent_days: Optional[int] = None
    exclude: List[str] = Field(default_factory=list)
    incremental: bool = True
    zotero_api_key: Optional[str] = None
    zotero_user_id: Optional[str] = None


class ImportRequest(SearchRequest):
    collection: Optional[str] = None
    no_organize: bool = False


class ReadRequest(SearchRequest):
    top_k: int = 5
    focus: Optional[str] = None
    language: str = "zh-CN"
    qwen_api_key: Optional[str] = None


class CollectionBriefRequest(BaseModel):
    collection_name: str = Field(..., min_length=1)
    top_k: int = 0
    focus: Optional[str] = None
    language: str = "zh-CN"
    qwen_api_key: Optional[str] = None
    zotero_api_key: Optional[str] = None
    zotero_user_id: Optional[str] = None


class CollectionDeepDiveRequest(BaseModel):
    collection_name: str = Field(..., min_length=1)
    selectors: str = Field(..., min_length=1)
    focus: Optional[str] = None
    language: str = "zh-CN"
    qwen_api_key: Optional[str] = None
    zotero_api_key: Optional[str] = None
    zotero_user_id: Optional[str] = None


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


def _split_markdown_by_sections(content: str, max_chars: int) -> List[str]:
    """
    Split long markdown by paper sections first, then by size fallback.
    """
    if len(content) <= max_chars:
        return [content]

    marker = "\n## ["
    if marker not in content:
        return [content[i:i + max_chars] for i in range(0, len(content), max_chars)]

    head, tail = content.split(marker, 1)
    sections = (marker + tail).split(marker)
    sections = [s if s.startswith("## [") else marker + s for s in sections if s.strip()]

    parts: List[str] = []
    current = head.strip() + "\n\n"
    for sec in sections:
        sec = sec.strip() + "\n\n"
        if len(current) + len(sec) <= max_chars:
            current += sec
        else:
            if current.strip():
                parts.append(current.strip() + "\n")
            if len(sec) > max_chars:
                chunks = [sec[i:i + max_chars] for i in range(0, len(sec), max_chars)]
                parts.extend([c.strip() + "\n" for c in chunks[:-1]])
                current = chunks[-1]
            else:
                current = sec

    if current.strip():
        parts.append(current.strip() + "\n")
    return parts


def _save_ai_report_auto(content: str, keywords: List[str], output_path: str) -> Dict[str, Any]:
    """
    Auto split long report into multiple files and create an index file.
    """
    split_chars = int(os.getenv("REPORT_SPLIT_CHARS", "80000"))
    parts = _split_markdown_by_sections(content, split_chars)
    if len(parts) == 1:
        single = _save_ai_report(content, keywords, output_path)
        return {"index_path": single, "part_paths": [single], "parts": 1}

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base_name = f"paperboom_ai_read_{'_'.join(keywords)}_{timestamp}".replace(" ", "_").replace("/", "_").replace("\\", "_")

    part_paths: List[str] = []
    for i, part in enumerate(parts, 1):
        p = os.path.join(output_path, f"{base_name}_part{i}.md")
        with open(p, "w", encoding="utf-8") as f:
            f.write("# PaperBoom AI Reading Report\n\n")
            f.write(f"**Part:** {i}/{len(parts)}\n\n")
            f.write(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
            f.write(f"**Keywords:** {', '.join(keywords)}\n\n")
            f.write(part)
        part_paths.append(p)

    index_path = os.path.join(output_path, f"{base_name}_index.md")
    with open(index_path, "w", encoding="utf-8") as f:
        f.write("# PaperBoom AI Reading Report (Index)\n\n")
        f.write(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        f.write(f"**Keywords:** {', '.join(keywords)}\n\n")
        f.write(f"Report was split into **{len(parts)}** parts.\n\n")
        for i, p in enumerate(part_paths, 1):
            f.write(f"- Part {i}: `{os.path.basename(p)}`\n")

    return {"index_path": index_path, "part_paths": part_paths, "parts": len(parts)}


def _cache_file_path() -> str:
    report_dir = os.path.join(os.path.dirname(__file__), "..", "reports")
    os.makedirs(report_dir, exist_ok=True)
    return os.path.join(report_dir, "paperboom_read_cache.json")


def _load_cache() -> Dict[str, Any]:
    path = _cache_file_path()
    if not os.path.exists(path):
        return {"entries": {}}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"entries": {}}


def _save_cache(cache: Dict[str, Any]) -> None:
    path = _cache_file_path()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)


def _cache_key(mode: str, arxiv_id: str, model: str) -> str:
    aid = (arxiv_id or "").strip().lower()
    return f"{mode}::{model.lower()}::{aid}"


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
            min_relevance=payload.min_relevance,
        )
    )
    filtered = filterer.filter(papers, keywords=keywords)
    if payload.exclude:
        filtered = filterer.exclude_papers(filtered, payload.exclude)
    return filtered


def _search_and_filter_incremental(payload: SearchRequest) -> List[Dict[str, Any]]:
    """
    Incremental search:
    - paginate arXiv results by start offset
    - skip papers already present in Zotero (global duplicate check)
    - return up to payload.limit new papers
    """
    if not payload.incremental:
        return _search_and_filter(payload)

    searcher = ArXivSearch(max_results=max(20, payload.limit * 3))
    keywords = payload.query.split()
    filterer = PaperFilter(
        FilterConfig(
            keywords=keywords,
            exclude_keywords=payload.exclude or None,
            min_relevance=payload.min_relevance,
        )
    )

    zotero = None
    try:
        zotero_api_key = (payload.zotero_api_key or "").strip() or os.getenv("ZOTERO_API_KEY")
        zotero_user_id = (payload.zotero_user_id or "").strip() or os.getenv("ZOTERO_USER_ID")
        zotero = ZoteroClient(
            ZoteroConfig(
                api_key=zotero_api_key,
                user_id=zotero_user_id,
            )
        )
    except Exception:
        zotero = None

    collected: List[Dict[str, Any]] = []
    seen_ids = set()
    batch_size = max(20, payload.limit * 3)
    max_rounds = 15

    for round_idx in range(max_rounds):
        start = round_idx * batch_size
        if payload.recent_days:
            batch = searcher.search_recent(payload.query, days=payload.recent_days, max_results=batch_size)
        else:
            batch = searcher.search(payload.query, max_results=batch_size, start=start)

        if not batch:
            break

        batch_filtered = filterer.filter(batch, keywords=keywords)
        if payload.exclude:
            batch_filtered = filterer.exclude_papers(batch_filtered, payload.exclude)

        for paper in batch_filtered:
            aid = (paper.get("arxiv_id") or "").lower()
            if aid and aid in seen_ids:
                continue
            if aid:
                seen_ids.add(aid)

            if zotero and zotero.check_duplicate(paper, fields=["doi", "arxiv_id", "title"]):
                continue

            collected.append(paper)
            if len(collected) >= payload.limit:
                return collected

        if len(batch) < batch_size:
            break

    return collected


def _extract_arxiv_id_from_item(item_data: Dict[str, Any]) -> Optional[str]:
    extra = (item_data.get("extra") or "").strip()
    marker = "arXiv:"
    if marker in extra:
        tail = extra.split(marker, 1)[1].strip().splitlines()[0].strip()
        if tail:
            return tail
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
    arxiv_url = data.get("url") or (f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else "")
    pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf" if arxiv_id else ""

    return {
        "rank": rank,
        "title": data.get("title", ""),
        "abstract": data.get("abstractNote", ""),
        "authors": authors,
        "author_count": len(authors),
        "arxiv_id": arxiv_id,
        "arxiv_url": arxiv_url,
        "pdf_url": pdf_url,
        "published": data.get("date", ""),
        "categories": [],
        "primary_category": None,
    }


def _match_selected_papers(papers: List[Dict[str, Any]], selectors: str) -> List[Dict[str, Any]]:
    tokens = [x.strip().lower() for x in selectors.split(",") if x.strip()]
    if not tokens:
        return []

    selected: List[Dict[str, Any]] = []
    for p in papers:
        title = (p.get("title") or "").lower()
        arxiv_id = (p.get("arxiv_id") or "").lower()
        if any(t == arxiv_id or t in title for t in tokens):
            selected.append(p)
    return selected


def _make_reader(override_api_key: Optional[str] = None) -> AIPaperReader:
    base_url = os.getenv("QWEN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    model = os.getenv("QWEN_MODEL", "qwen3.5-plus")
    api_key = (override_api_key or "").strip() or os.getenv("QWEN_API_KEY")
    if "dashscope.aliyuncs.com" not in base_url:
        raise ValueError("Only DashScope/Qwen base URL is allowed in this app.")
    if not model.lower().startswith("qwen"):
        raise ValueError("Only Qwen models are allowed in this app.")
    return AIPaperReader(
        AIReaderConfig(
            api_key=api_key,
            base_url=base_url,
            model=model,
            timeout_seconds=int(os.getenv("QWEN_TIMEOUT_SECONDS", "300")),
        )
    )


def _make_zotero(override_api_key: Optional[str] = None, override_user_id: Optional[str] = None, default_collection: Optional[str] = None) -> ZoteroClient:
    zotero_api_key = (override_api_key or "").strip() or os.getenv("ZOTERO_API_KEY")
    zotero_user_id = (override_user_id or "").strip() or os.getenv("ZOTERO_USER_ID")
    return ZoteroClient(
        ZoteroConfig(
            api_key=zotero_api_key,
            user_id=zotero_user_id,
            default_collection=default_collection or "PaperBoom",
        )
    )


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
    :root{--bg:#f5f7fb;--card:#fff;--text:#111827;--muted:#6b7280;--accent:#0f766e;--line:#dbe1ea;}
    body{margin:0;background:linear-gradient(120deg,#eef4ff,#f8fffc);font-family:"Segoe UI",system-ui,sans-serif;color:var(--text);}
    .wrap{max-width:1240px;margin:24px auto;padding:0 16px;}
    .card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px;box-shadow:0 8px 24px rgba(0,0,0,.04);}
    .grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;}
    .field{display:flex;flex-direction:column;gap:6px;}
    .field label{font-size:13px;font-weight:700;color:#374151;}
    .field small{font-size:12px;color:#6b7280;line-height:1.35;}
    input,select,button{width:100%;padding:10px;border-radius:10px;border:1px solid #cbd5e1;font-size:14px;box-sizing:border-box;}
    button{background:var(--accent);color:#fff;border:none;font-weight:700;cursor:pointer;}
    .row{display:flex;gap:10px;margin-top:10px;flex-wrap:wrap;}
    .result{margin-top:14px;white-space:pre-wrap;background:#0b1220;color:#d1e7ff;padding:12px;border-radius:10px;max-height:460px;overflow:auto;font-family:Consolas,monospace;font-size:13px;}
    .meta{color:var(--muted);font-size:13px;}
    @media(max-width:980px){.grid{grid-template-columns:repeat(2,minmax(0,1fr));}}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="card">
      <h1>PaperBoom Web App</h1>
      <div class="meta">两阶段流程（都基于 PDF 全文）：① 指定文件夹生成创新点简报；② 指定论文生成全文精读。报告保存到项目 <code>reports/</code>，超长会自动分卷导出。</div>
      <div class="meta">检索默认启用增量模式：会自动跳过 Zotero 里已存在的论文，尽量返回新论文。</div>
      <div class="grid" style="margin-top:12px;">
        <div class="field"><label>检索词 query</label><input id="query" value="EEG sleep"/><small>检索主题关键词。</small></div>
        <div class="field"><label>检索数量 limit</label><input id="limit" type="number" value="30" min="1" max="200"/><small>从 arXiv 拉取的候选数上限。</small></div>
        <div class="field"><label>相关度 min_relevance</label><input id="relevance" type="number" value="0.3" step="0.1" min="0" max="1"/><small>值越高过滤越严格。</small></div>
        <div class="field"><label>最近天数 recent_days</label><input id="recentDays" type="number" placeholder="可空" min="1"/><small>仅保留最近 N 天。</small></div>
        <div class="field"><label>排除词 exclude</label><input id="exclude" placeholder="逗号分隔"/><small>去掉不想要的方向。</small></div>
        <div class="field"><label>篇数 top_k</label><input id="topk" type="number" value="5" min="0" max="200"/><small>0 表示全部（文件夹简报时）。</small></div>
        <div class="field"><label>关注维度 focus</label><input id="focus" placeholder="创新点、贡献、实验、局限"/><small>自定义分析重点。</small></div>
        <div class="field"><label>语言 language</label><select id="lang"><option value="zh-CN">中文</option><option value="en">English</option></select><small>报告输出语言。</small></div>
        <div class="field"><label>Qwen API Key</label><input id="qwenApiKey" type="password" placeholder="可空；不填则使用 .env"/><small>建议网页临时输入，不写入代码与报告。</small></div>
        <div class="field"><label>Zotero API Key</label><input id="zoteroApiKey" type="password" placeholder="可空；不填则使用 .env"/><small>用于导入与按文件夹读取。</small></div>
        <div class="field"><label>Zotero User ID</label><input id="zoteroUserId" placeholder="可空；不填则使用 .env"/><small>与 Zotero API Key 配套使用。</small></div>
        <div class="field"><label>导入集合名 collection</label><input id="importCollection" placeholder="可空；留空=检索词"/><small>导入 Zotero 的文件夹名。</small></div>
        <div class="field"><label>简报来源文件夹 collection_name</label><input id="briefCollection" placeholder="例如 EEG sleep"/><small>阶段 1：按文件夹生成“PDF 全文简报”。</small></div>
        <div class="field"><label>精读指定论文 selectors</label><input id="deepSelectors" placeholder="逗号分隔：arXiv ID 或标题关键词"/><small>阶段 2：只精读你指定的论文。</small></div>
      </div>
      <div class="row">
        <button onclick="doSearch()">仅检索</button>
        <button onclick="doImport()">检索并导入 Zotero</button>
        <button onclick="doRead()">检索并全文精读</button>
        <button onclick="doCollectionBrief()">按文件夹生成 AI 简报（阶段1）</button>
        <button onclick="doCollectionDeepDive()">按指定论文生成精读（阶段2）</button>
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
    exclude: (document.getElementById('exclude').value || '').split(',').map(x => x.trim()).filter(Boolean),
    zotero_api_key: (document.getElementById('zoteroApiKey').value || '').trim() || null,
    zotero_user_id: (document.getElementById('zoteroUserId').value || '').trim() || null
  };
}
function show(x){ document.getElementById('result').textContent = typeof x === 'string' ? x : JSON.stringify(x, null, 2); }
async function post(url, payload){
  show('处理中，请稍候...');
  const r = await fetch(url, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)});
  const raw = await r.text();
  let data = null;
  try { data = JSON.parse(raw); } catch(_) { data = { detail: raw || `HTTP ${r.status}` }; }
  if(!r.ok){ throw new Error(data.detail || JSON.stringify(data)); }
  return data;
}
async function doSearch(){ try{ show(await post('/api/search', basePayload())); } catch(e){ show('错误: ' + e.message); } }
async function doImport(){ try{
  const p = basePayload();
  p.collection = (document.getElementById('importCollection').value || '').trim() || null;
  p.no_organize = false;
  show(await post('/api/import', p));
} catch(e){ show('错误: ' + e.message); } }
async function doRead(){ try{
  const p = basePayload();
  p.top_k = Number(document.getElementById('topk').value || 5);
  p.focus = document.getElementById('focus').value || null;
  p.language = document.getElementById('lang').value;
  p.qwen_api_key = (document.getElementById('qwenApiKey').value || '').trim() || null;
  show(await post('/api/read', p));
} catch(e){ show('错误: ' + e.message); } }
async function doCollectionBrief(){ try{
  const name = (document.getElementById('briefCollection').value || '').trim();
  if(!name){ throw new Error('请先填写简报来源文件夹'); }
  const p = {
    collection_name: name,
    top_k: Number(document.getElementById('topk').value || 0),
    focus: document.getElementById('focus').value || null,
    language: document.getElementById('lang').value,
    qwen_api_key: (document.getElementById('qwenApiKey').value || '').trim() || null,
    zotero_api_key: (document.getElementById('zoteroApiKey').value || '').trim() || null,
    zotero_user_id: (document.getElementById('zoteroUserId').value || '').trim() || null
  };
  show(await post('/api/read-from-collection', p));
} catch(e){ show('错误: ' + e.message); } }
async function doCollectionDeepDive(){ try{
  const name = (document.getElementById('briefCollection').value || '').trim();
  const selectors = (document.getElementById('deepSelectors').value || '').trim();
  if(!name){ throw new Error('请先填写简报来源文件夹'); }
  if(!selectors){ throw new Error('请先填写精读指定论文 selectors'); }
  const p = {
    collection_name: name,
    selectors,
    focus: document.getElementById('focus').value || null,
    language: document.getElementById('lang').value,
    qwen_api_key: (document.getElementById('qwenApiKey').value || '').trim() || null,
    zotero_api_key: (document.getElementById('zoteroApiKey').value || '').trim() || null,
    zotero_user_id: (document.getElementById('zoteroUserId').value || '').trim() || null
  };
  show(await post('/api/deepdive-from-collection', p));
} catch(e){ show('错误: ' + e.message); } }
</script>
</body>
</html>
"""


@app.post("/api/search")
def api_search(payload: SearchRequest) -> Dict[str, Any]:
    papers = _search_and_filter_incremental(payload)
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
        ],
    }


@app.post("/api/import")
def api_import(payload: ImportRequest) -> Dict[str, Any]:
    papers = _search_and_filter_incremental(payload)
    if not papers:
        return {"query": payload.query, "imported": 0, "message": "No papers found after filtering."}

    try:
        zotero = _make_zotero(payload.zotero_api_key, payload.zotero_user_id, payload.collection or "PaperBoom")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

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
                tags_config_path=os.path.join(os.path.dirname(__file__), "..", "config", "tags.yaml"),
            )
        )

    existing_papers: List[Dict[str, Any]] = []
    success = 0
    duplicates = 0
    failed = 0

    for paper in papers:
        if organizer:
            org = organizer.organize_paper(paper, existing_papers)
            if org.get("is_duplicate"):
                duplicates += 1
                continue

        # Global duplicate check against current Zotero library
        if zotero.check_duplicate(paper, fields=["doi", "arxiv_id", "title"]):
            duplicates += 1
            continue

        result = zotero.create_item(paper, collection_key)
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
        "failed": failed,
    }


@app.post("/api/read")
def api_read(payload: ReadRequest) -> Dict[str, Any]:
    papers = _search_and_filter_incremental(payload)
    if not papers:
        return {"query": payload.query, "message": "No papers found after filtering."}

    selected = papers if payload.top_k <= 0 else papers[: payload.top_k]
    try:
        reader = _make_reader(payload.qwen_api_key)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    try:
        report = reader.analyze_papers_fulltext(
            selected,
            user_query=payload.query,
            focus=payload.focus,
            output_language=payload.language,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI reading failed: {e}")

    report_dir = os.path.join(os.path.dirname(__file__), "..", "reports")
    os.makedirs(report_dir, exist_ok=True)
    export_info = _save_ai_report_auto(report, payload.query.split(), report_dir)

    return {
        "query": payload.query,
        "selected_for_reading": len(selected),
        "report_path": os.path.abspath(export_info["index_path"]),
        "part_paths": [os.path.abspath(p) for p in export_info["part_paths"]],
        "parts": export_info["parts"],
        "preview": report[:1200],
    }


@app.post("/api/read-from-collection")
def api_read_from_collection(payload: CollectionBriefRequest) -> Dict[str, Any]:
    try:
        zotero = _make_zotero(payload.zotero_api_key, payload.zotero_user_id)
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

    try:
        reader = _make_reader(payload.qwen_api_key)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    focus_text = payload.focus or "每篇论文的核心创新点、核心贡献、简要介绍"
    cache = _load_cache()
    entries = cache.setdefault("entries", {})
    cached_hits = 0
    new_reads = 0
    per_notes: List[Dict[str, Any]] = []

    for i, p in enumerate(papers, 1):
        aid = (p.get("arxiv_id") or "").strip()
        key = _cache_key("overview_fulltext", aid, os.getenv("QWEN_MODEL", "qwen3.5-plus"))
        if aid and key in entries:
            cached_hits += 1
            note = entries[key].get("note", "")
        else:
            try:
                note = reader.brief_single_fulltext(
                    p,
                    user_query=f"Zotero文件夹简报: {payload.collection_name}",
                    focus=focus_text,
                    output_language=payload.language,
                )
                new_reads += 1
                if aid:
                    entries[key] = {"note": note, "updated_at": datetime.now().isoformat()}
            except Exception as e:
                note = f"读取失败：{e}"
        per_notes.append(
            {
                "rank": i,
                "title": p.get("title", ""),
                "arxiv_id": aid,
                "note": note,
            }
        )

    _save_cache(cache)

    # Build report from cached/new per-paper notes + lightweight synthesis
    preview_inputs = [
        {
            "rank": x["rank"],
            "title": x["title"],
            "arxiv_id": x["arxiv_id"],
            "note_preview": (x["note"][:1000] + "...") if len(x["note"]) > 1000 else x["note"],
        }
        for x in per_notes
    ]
    overview = reader._chat(
        messages=[
            {"role": "system", "content": "You are a concise technical report writer."},
            {
                "role": "user",
                "content": (
                    f"Output language: {payload.language}\n"
                    f"Collection: {payload.collection_name}\n\n"
                    "Write a compact overview with:\n"
                    "1) 本次简报概览\n2) 横向对比\n3) 建议进入阶段2精读的论文\n\n"
                    f"Inputs:\n{json.dumps(preview_inputs, ensure_ascii=False)}"
                ),
            },
        ],
        max_tokens=1600,
    )
    detail_sections = "\n\n".join(
        [f"## [{x['rank']}] {x['title']} ({x['arxiv_id']})\n\n{x['note']}" for x in per_notes]
    )
    report = (
        "# 阶段1：文件夹全文简报\n\n"
        f"- Collection: `{payload.collection_name}`\n"
        f"- Total papers: {len(per_notes)}\n"
        f"- Cache hits: {cached_hits}\n"
        f"- New reads: {new_reads}\n\n"
        f"{overview}\n\n"
        "## 逐篇简报\n\n"
        f"{detail_sections}"
    )

    report_dir = os.path.join(os.path.dirname(__file__), "..", "reports")
    os.makedirs(report_dir, exist_ok=True)
    export_info = _save_ai_report_auto(report, [payload.collection_name, "overview"], report_dir)

    return {
        "collection_name": payload.collection_name,
        "items_used": len(papers),
        "cache_hits": cached_hits,
        "new_reads": new_reads,
        "report_path": os.path.abspath(export_info["index_path"]),
        "part_paths": [os.path.abspath(p) for p in export_info["part_paths"]],
        "parts": export_info["parts"],
        "preview": report[:1200],
    }


@app.post("/api/deepdive-from-collection")
def api_deepdive_from_collection(payload: CollectionDeepDiveRequest) -> Dict[str, Any]:
    try:
        zotero = _make_zotero(payload.zotero_api_key, payload.zotero_user_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    collection = zotero.get_collection_by_name(payload.collection_name)
    if not collection:
        raise HTTPException(status_code=404, detail=f"Collection not found: {payload.collection_name}")

    items = zotero.get_collection_items(collection.get("key"), limit=2000)
    papers = [_zotero_item_to_paper(item, idx + 1) for idx, item in enumerate(items)]
    papers = [p for p in papers if p.get("title")]
    if not papers:
        raise HTTPException(status_code=404, detail="Collection items are missing paper metadata.")

    selected = _match_selected_papers(papers, payload.selectors)
    if not selected:
        raise HTTPException(
            status_code=404,
            detail="No papers matched selectors. Use arXiv ID or title keywords, comma-separated.",
        )

    try:
        reader = _make_reader(payload.qwen_api_key)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    focus_text = payload.focus or "创新点、贡献、关键实验证据、局限性、精读建议"
    cache = _load_cache()
    entries = cache.setdefault("entries", {})
    cached_hits = 0
    new_reads = 0
    per_notes: List[Dict[str, Any]] = []

    for i, p in enumerate(selected, 1):
        aid = (p.get("arxiv_id") or "").strip()
        key = _cache_key("deepdive_fulltext", aid, os.getenv("QWEN_MODEL", "qwen3.5-plus"))
        if aid and key in entries:
            cached_hits += 1
            note = entries[key].get("note", "")
        else:
            try:
                note = reader.deepdive_single_fulltext(
                    p,
                    user_query=f"Zotero精读: {payload.collection_name}",
                    focus=focus_text,
                    output_language=payload.language,
                )
                new_reads += 1
                if aid:
                    entries[key] = {"note": note, "updated_at": datetime.now().isoformat()}
            except Exception as e:
                note = f"读取失败：{e}"
        per_notes.append(
            {"rank": i, "title": p.get("title", ""), "arxiv_id": aid, "note": note}
        )

    _save_cache(cache)

    preview_inputs = [
        {
            "rank": x["rank"],
            "title": x["title"],
            "arxiv_id": x["arxiv_id"],
            "note_preview": (x["note"][:1200] + "...") if len(x["note"]) > 1200 else x["note"],
        }
        for x in per_notes
    ]
    overview = reader._chat(
        messages=[
            {"role": "system", "content": "You are a concise deep-reading synthesis writer."},
            {
                "role": "user",
                "content": (
                    f"Output language: {payload.language}\nCollection: {payload.collection_name}\n\n"
                    "Write a concise deep-dive overview with: methods comparison, innovation comparison, and next reading order.\n\n"
                    f"Inputs:\n{json.dumps(preview_inputs, ensure_ascii=False)}"
                ),
            },
        ],
        max_tokens=1800,
    )
    detail_sections = "\n\n".join(
        [f"## [{x['rank']}] {x['title']} ({x['arxiv_id']})\n\n{x['note']}" for x in per_notes]
    )
    report = (
        "# 阶段2：指定论文全文精读\n\n"
        f"- Collection: `{payload.collection_name}`\n"
        f"- Selectors: `{payload.selectors}`\n"
        f"- Selected papers: {len(per_notes)}\n"
        f"- Cache hits: {cached_hits}\n"
        f"- New reads: {new_reads}\n\n"
        f"{overview}\n\n"
        "## 逐篇精读\n\n"
        f"{detail_sections}"
    )

    report_dir = os.path.join(os.path.dirname(__file__), "..", "reports")
    os.makedirs(report_dir, exist_ok=True)
    export_info = _save_ai_report_auto(report, [payload.collection_name, "deepdive"], report_dir)

    return {
        "collection_name": payload.collection_name,
        "selectors": payload.selectors,
        "selected_for_deepdive": len(selected),
        "cache_hits": cached_hits,
        "new_reads": new_reads,
        "report_path": os.path.abspath(export_info["index_path"]),
        "part_paths": [os.path.abspath(p) for p in export_info["part_paths"]],
        "parts": export_info["parts"],
        "preview": report[:1200],
    }
