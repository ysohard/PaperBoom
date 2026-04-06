"""
AI Paper Reader V2

Qwen-driven paper briefing and deep-reading with:
- Abstract-level structured briefing (for stage 1 triage)
- PDF full-text deep reading (for stage 2 deep dive)
"""

import io
import json
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import requests
from pypdf import PdfReader


@dataclass
class AIReaderConfig:
    api_key: str
    base_url: str
    model: str
    timeout_seconds: int = 300
    temperature: float = 0.2
    max_output_tokens: int = 3200
    max_pdf_chars: int = 220000
    retries: int = 2


class AIPaperReader:
    def __init__(self, config: AIReaderConfig):
        if not config.api_key:
            raise ValueError("QWEN_API_KEY is required")
        if not config.base_url:
            raise ValueError("QWEN_BASE_URL is required")
        if not config.model:
            raise ValueError("QWEN_MODEL is required")
        self.config = config
        self.session = requests.Session()
        self.session.trust_env = False

    def analyze_papers(
        self,
        papers: List[Dict[str, Any]],
        user_query: str,
        focus: Optional[str] = None,
        output_language: str = "zh-CN",
    ) -> str:
        """
        Stage 1 briefing (FULL-TEXT PDF reading).
        """
        focus_text = focus or "core innovation, method modules, dataset, contribution, limitation, deep-reading cues"
        per_notes: List[Dict[str, Any]] = []

        for i, p in enumerate(papers, 1):
            title = p.get("title", "")
            arxiv_id = p.get("arxiv_id", "")
            pdf_url = p.get("pdf_url") or f"https://arxiv.org/pdf/{arxiv_id}.pdf"

            try:
                full_text = self._download_and_extract_pdf(pdf_url)
                if not full_text.strip():
                    raise RuntimeError("empty extracted text")
            except Exception as e:
                per_notes.append(
                    {
                        "rank": i,
                        "title": title,
                        "arxiv_id": arxiv_id,
                        "status": "failed",
                        "error": str(e),
                    }
                )
                continue

            brief_prompt = (
                f"Topic: {user_query}\n"
                f"Focus: {focus_text}\n"
                f"Output language: {output_language}\n"
                f"Paper: {title} ({arxiv_id})\n\n"
                "Generate a concise but substantive FULL-TEXT briefing in Markdown.\n"
                "Required sections for this paper:\n"
                "1) 论文一句话定位\n"
                "2) 方法概述（详细）：给出方法流程，并解释主要模块及其作用\n"
                "3) 主要模块拆解（至少3个模块，写明输入/输出/核心机制）\n"
                "4) 核心创新（3-5条，具体说明“新在何处”）\n"
                "5) 采用的数据集与评测设置\n"
                "6) 主要贡献（3-5条，区分方法贡献与实验贡献）\n"
                "7) 局限性与风险\n"
                "8) 是否建议精读（给出理由）\n\n"
                "Rules:\n"
                "- Must rely on provided full text.\n"
                "- If something cannot be confirmed from text, explicitly mark uncertainty.\n"
                "- Keep language practical and easy to scan.\n\n"
                f"Full text:\n{full_text}"
            )

            note = self._chat(
                messages=[
                    {
                        "role": "system",
                        "content": "You are a strict research analyst. Use only provided full text.",
                    },
                    {"role": "user", "content": brief_prompt},
                ],
                max_tokens=2200,
            )
            per_notes.append(
                {
                    "rank": i,
                    "title": title,
                    "arxiv_id": arxiv_id,
                    "status": "ok",
                    "note": note,
                }
            )

        ok_notes = [x for x in per_notes if x["status"] == "ok"]
        failed = [x for x in per_notes if x["status"] != "ok"]
        if not ok_notes:
            detail = "\n".join([f"- [{x['rank']}] {x['title']} ({x['arxiv_id']}): {x['error']}" for x in failed])
            raise RuntimeError(f"All full-text reads failed.\n{detail}")

        synthesis_input = [
            {
                "rank": x["rank"],
                "title": x["title"],
                "arxiv_id": x["arxiv_id"],
                "brief_preview": (x["note"][:1200] + "...") if len(x["note"]) > 1200 else x["note"],
            }
            for x in ok_notes
        ]
        overview = self._chat(
            messages=[
                {
                    "role": "system",
                    "content": "You are a polished technical writer creating stage-1 paper briefings.",
                },
                {
                    "role": "user",
                    "content": (
                        f"Topic: {user_query}\nOutput language: {output_language}\n\n"
                        "Create a stage-1 briefing report in Markdown with sections:\n"
                        "1) 全文简报总览\n"
                        "2) 横向对比表\n"
                        "3) 推荐进入阶段2精读的论文清单（含理由）\n\n"
                        "不要重复展开逐篇全文内容，逐篇内容将由系统拼接。\n\n"
                        f"Inputs:\n{json.dumps(synthesis_input, ensure_ascii=False)}"
                    ),
                },
            ],
            max_tokens=1800,
        )

        detail_sections = []
        for x in ok_notes:
            detail_sections.append(
                f"## [{x['rank']}] {x['title']} ({x['arxiv_id']})\n\n{x['note']}"
            )
        details = "\n\n".join(detail_sections)

        synthesis = (
            "# 阶段1：全文简报（逐篇）\n\n"
            f"{overview}\n\n"
            "## 逐篇结构化简报（全文提取）\n\n"
            f"{details}"
        )

        if failed:
            fail_block = "\n".join([f"- [{x['rank']}] {x['title']} ({x['arxiv_id']}): {x['error']}" for x in failed])
            synthesis += "\n\n## Full-text Read Failures\n\n" + fail_block

        return synthesis

    def brief_single_fulltext(
        self,
        paper: Dict[str, Any],
        user_query: str,
        focus: Optional[str] = None,
        output_language: str = "zh-CN",
    ) -> str:
        focus_text = focus or "core innovation, method modules, dataset, contribution, limitation"
        title = paper.get("title", "")
        arxiv_id = paper.get("arxiv_id", "")
        pdf_url = paper.get("pdf_url") or f"https://arxiv.org/pdf/{arxiv_id}.pdf"
        full_text = self._download_and_extract_pdf(pdf_url)
        if not full_text.strip():
            raise RuntimeError("empty extracted text")

        brief_prompt = (
            f"Topic: {user_query}\n"
            f"Focus: {focus_text}\n"
            f"Output language: {output_language}\n"
            f"Paper: {title} ({arxiv_id})\n\n"
            "Generate a concise but substantive FULL-TEXT briefing in Markdown.\n"
            "Required sections:\n"
            "1) 论文一句话定位\n"
            "2) 方法概述（详细）\n"
            "3) 主要模块拆解（至少3个模块，含输入/输出/机制）\n"
            "4) 核心创新（3-5条）\n"
            "5) 采用的数据集与评测设置\n"
            "6) 主要贡献（3-5条）\n"
            "7) 局限性与风险\n"
            "8) 是否建议精读（理由）\n\n"
            f"Full text:\n{full_text}"
        )
        return self._chat(
            messages=[
                {"role": "system", "content": "You are a strict research analyst. Use only provided full text."},
                {"role": "user", "content": brief_prompt},
            ],
            max_tokens=2200,
        )

    def deepdive_single_fulltext(
        self,
        paper: Dict[str, Any],
        user_query: str,
        focus: Optional[str] = None,
        output_language: str = "zh-CN",
    ) -> str:
        focus_text = focus or "innovation, contribution, evidence, limitations, replication"
        title = paper.get("title", "")
        arxiv_id = paper.get("arxiv_id", "")
        pdf_url = paper.get("pdf_url") or f"https://arxiv.org/pdf/{arxiv_id}.pdf"
        full_text = self._download_and_extract_pdf(pdf_url)
        if not full_text.strip():
            raise RuntimeError("empty extracted text")

        prompt = (
            f"Topic: {user_query}\n"
            f"Focus: {focus_text}\n"
            f"Output language: {output_language}\n"
            f"Paper: {title} ({arxiv_id})\n\n"
            "Produce a detailed Markdown deep-dive with sections:\n"
            "1) 方法概述\n"
            "2) 主要模块拆解（模块职责、输入输出、与其他模块关系）\n"
            "3) 核心创新 (3-6 bullets)\n"
            "4) 采用的数据集/评测设置\n"
            "5) 主要贡献 (3-6 bullets)\n"
            "6) 关键证据\n"
            "7) 局限与风险\n"
            "8) 复现与精读建议\n\n"
            f"Full text:\n{full_text}"
        )
        return self._chat(
            messages=[
                {"role": "system", "content": "You are a strict research reviewer. Use only provided full text."},
                {"role": "user", "content": prompt},
            ],
            max_tokens=2400,
        )

    def analyze_papers_fulltext(
        self,
        papers: List[Dict[str, Any]],
        user_query: str,
        focus: Optional[str] = None,
        output_language: str = "zh-CN",
    ) -> str:
        """
        Stage 2 deep reading (download PDF -> extract full text -> analyze).
        """
        focus_text = focus or "innovation, contribution, evidence, limitations, replication"
        per_notes: List[Dict[str, Any]] = []

        for i, p in enumerate(papers, 1):
            title = p.get("title", "")
            arxiv_id = p.get("arxiv_id", "")
            pdf_url = p.get("pdf_url") or f"https://arxiv.org/pdf/{arxiv_id}.pdf"

            try:
                full_text = self._download_and_extract_pdf(pdf_url)
                if not full_text.strip():
                    raise RuntimeError("empty extracted text")
            except Exception as e:
                per_notes.append(
                    {
                        "rank": i,
                        "title": title,
                        "arxiv_id": arxiv_id,
                        "status": "failed",
                        "error": str(e),
                    }
                )
                continue

            prompt = (
                f"Topic: {user_query}\n"
                f"Focus: {focus_text}\n"
                f"Output language: {output_language}\n"
                f"Paper: {title} ({arxiv_id})\n\n"
                "Produce a detailed Markdown deep-dive with sections:\n"
                "1) 方法概述\n"
                "2) 主要模块拆解（模块职责、输入输出、与其他模块关系）\n"
                "3) 核心创新 (3-6 bullets, concrete novelty)\n"
                "4) 采用的数据集/评测设置\n"
                "5) 主要贡献 (3-6 bullets, method vs experiment vs application)\n"
                "6) 关键证据 (what in experiments supports the claims)\n"
                "7) 局限与风险\n"
                "8) 复现与精读建议 (which sections/tables to focus)\n\n"
                "Requirements:\n"
                "- Be specific, not generic.\n"
                "- If not inferable from extracted text, say so explicitly.\n"
                "- Prefer evidence-like statements.\n\n"
                f"Full text:\n{full_text}"
            )

            note = self._chat(
                messages=[
                    {
                        "role": "system",
                        "content": "You are a strict research reviewer. Use only provided full text.",
                    },
                    {"role": "user", "content": prompt},
                ],
                max_tokens=2400,
            )
            per_notes.append(
                {
                    "rank": i,
                    "title": title,
                    "arxiv_id": arxiv_id,
                    "status": "ok",
                    "note": note,
                }
            )

        ok_notes = [x for x in per_notes if x["status"] == "ok"]
        failed = [x for x in per_notes if x["status"] != "ok"]
        if not ok_notes:
            detail = "\n".join([f"- [{x['rank']}] {x['title']} ({x['arxiv_id']}): {x['error']}" for x in failed])
            raise RuntimeError(f"All full-text reads failed.\n{detail}")

        synthesis_input = [
            {
                "rank": x["rank"],
                "title": x["title"],
                "arxiv_id": x["arxiv_id"],
                "analysis_preview": (x["note"][:1400] + "...") if len(x["note"]) > 1400 else x["note"],
            }
            for x in ok_notes
        ]
        overview = self._chat(
            messages=[
                {
                    "role": "system",
                    "content": "You are a high-quality literature synthesis assistant.",
                },
                {
                    "role": "user",
                    "content": (
                        f"Topic: {user_query}\nOutput language: {output_language}\n\n"
                        "Create a polished final report with:\n"
                        "1) 全文精读总览\n"
                        "2) 横向对比与结论\n"
                        "3) 推荐下一步精读顺序\n"
                        "4) 候选复现路线\n\n"
                        "不要重复展开逐篇全文内容，逐篇内容将由系统拼接。\n\n"
                        f"Inputs:\n{json.dumps(synthesis_input, ensure_ascii=False)}"
                    ),
                },
            ],
            max_tokens=2000,
        )

        detail_sections = []
        for x in ok_notes:
            detail_sections.append(
                f"## [{x['rank']}] {x['title']} ({x['arxiv_id']})\n\n{x['note']}"
            )
        details = "\n\n".join(detail_sections)

        synthesis = (
            "# 阶段2：全文精读报告\n\n"
            f"{overview}\n\n"
            "## 逐篇精读要点（全文提取）\n\n"
            f"{details}"
        )

        if failed:
            fail_block = "\n".join([f"- [{x['rank']}] {x['title']} ({x['arxiv_id']}): {x['error']}" for x in failed])
            synthesis += "\n\n## Full-text Read Failures\n\n" + fail_block
        return synthesis

    def _download_and_extract_pdf(self, pdf_url: str) -> str:
        response = self.session.get(pdf_url, timeout=self.config.timeout_seconds)
        if response.status_code != 200:
            raise RuntimeError(f"PDF download failed: {response.status_code}")

        reader = PdfReader(io.BytesIO(response.content))
        chunks: List[str] = []
        for page in reader.pages:
            txt = page.extract_text() or ""
            if txt:
                chunks.append(txt)
        full_text = "\n\n".join(chunks)
        if len(full_text) > self.config.max_pdf_chars:
            full_text = full_text[: self.config.max_pdf_chars]
        return full_text

    def _chat(
        self,
        messages: List[Dict[str, str]],
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
    ) -> str:
        payload = {
            "model": self.config.model,
            "messages": messages,
            "temperature": self.config.temperature if temperature is None else temperature,
            "max_tokens": max_tokens or self.config.max_output_tokens,
        }
        endpoint = self._chat_endpoint()
        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }

        last_error: Optional[Exception] = None
        for attempt in range(self.config.retries + 1):
            try:
                r = self.session.post(endpoint, headers=headers, json=payload, timeout=self.config.timeout_seconds)
                if r.status_code != 200:
                    raise RuntimeError(f"Qwen API request failed: {r.status_code} {r.text[:500]}")
                data = r.json()
                choices = data.get("choices", [])
                if not choices:
                    raise RuntimeError(f"Qwen API returned no choices: {data}")
                content = choices[0].get("message", {}).get("content")
                if not content:
                    raise RuntimeError(f"Qwen API returned empty content: {data}")
                return content
            except Exception as e:
                last_error = e
                if attempt < self.config.retries:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise
        raise RuntimeError(f"Chat failed: {last_error}")

    def _chat_endpoint(self) -> str:
        base = self.config.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"
