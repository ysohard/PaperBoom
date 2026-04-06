"""
AI Paper Reader Module

Uses OpenAI-compatible chat completion APIs (e.g., DashScope/Qwen)
to analyze arXiv papers with full-text reading.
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
    """Configuration for AI paper reading."""
    api_key: str
    base_url: str
    model: str
    timeout_seconds: int = 240
    temperature: float = 0.2
    max_output_tokens: int = 2500
    max_pdf_chars: int = 220000
    retries: int = 2


class AIPaperReader:
    """AI-powered paper reading using OpenAI-compatible endpoints."""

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
        output_language: str = "zh-CN"
    ) -> str:
        """
        Legacy abstract-based analysis (kept for compatibility).
        """
        compact_papers = []
        for idx, paper in enumerate(papers, 1):
            compact_papers.append({
                "rank": idx,
                "title": paper.get("title", ""),
                "authors": paper.get("authors", [])[:8],
                "published": paper.get("published", ""),
                "arxiv_id": paper.get("arxiv_id", ""),
                "arxiv_url": paper.get("arxiv_url", ""),
                "categories": paper.get("categories", [])[:6],
                "abstract": (paper.get("abstract", "") or "")[:4000],
            })

        focus_text = focus or "method, dataset, metrics, findings, limitations, clinical value"
        messages = [
            {
                "role": "system",
                "content": (
                    "你是一名严谨的科研助手。你会阅读论文元信息和摘要，并输出结构化分析。"
                    "不要编造细节，不确定时请明确说明。"
                )
            },
            {
                "role": "user",
                "content": (
                    f"研究主题：{user_query}\n"
                    f"关注维度：{focus_text}\n"
                    f"输出语言：{output_language}\n\n"
                    "请输出 Markdown，包含：核心论文速览、逐篇笔记、跨论文对比、建议阅读顺序、研究空白。\n\n"
                    f"论文 JSON：\n{json.dumps(compact_papers, ensure_ascii=False)}"
                )
            }
        ]
        return self._chat(messages)

    def analyze_papers_fulltext(
        self,
        papers: List[Dict[str, Any]],
        user_query: str,
        focus: Optional[str] = None,
        output_language: str = "zh-CN"
    ) -> str:
        """
        Full-text paper reading pipeline:
        1) Download PDF
        2) Extract full text
        3) Per-paper deep analysis
        4) Cross-paper synthesis
        """
        focus_text = focus or "创新点、贡献、实验证据、局限性、复现要点"
        per_paper_notes: List[Dict[str, Any]] = []

        for idx, paper in enumerate(papers, 1):
            title = paper.get("title", "")
            arxiv_id = paper.get("arxiv_id", "")
            pdf_url = paper.get("pdf_url") or f"https://arxiv.org/pdf/{arxiv_id}.pdf"

            try:
                full_text = self._download_and_extract_pdf(pdf_url)
                if not full_text.strip():
                    raise RuntimeError("PDF text extraction returned empty text")
            except Exception as e:
                per_paper_notes.append({
                    "rank": idx,
                    "arxiv_id": arxiv_id,
                    "title": title,
                    "status": "failed",
                    "error": str(e),
                    "note": f"未能完成全文解析：{e}"
                })
                continue

            analysis_prompt = (
                f"研究主题：{user_query}\n"
                f"关注维度：{focus_text}\n"
                f"输出语言：{output_language}\n\n"
                f"请对论文做“全文精读”并输出 Markdown。\n"
                f"论文信息：标题={title}，arXiv={arxiv_id}\n\n"
                "输出模板（必须包含）：\n"
                "1) 研究问题\n"
                "2) 方法与技术路线\n"
                "3) 核心创新点（3-6条，每条写清楚“新在何处”）\n"
                "4) 核心贡献（3-6条，区分方法贡献/实验贡献/应用贡献）\n"
                "5) 关键实验与证据\n"
                "6) 局限性与潜在风险\n"
                "7) 精读要点（建议重点阅读的章节与复现步骤）\n\n"
                "要求：\n"
                "- 内容要具体，不要空泛结论。\n"
                "- 对不确定内容必须标注“根据当前全文提取无法确认”。\n"
                "- 尽量引用文中术语来支持判断。\n\n"
                f"以下是论文全文文本：\n{full_text}"
            )

            note = self._chat(
                messages=[
                    {
                        "role": "system",
                        "content": "你是严谨的科研论文评审助手。必须基于给定全文内容输出，不得编造。"
                    },
                    {"role": "user", "content": analysis_prompt}
                ],
                max_tokens=2200
            )

            per_paper_notes.append({
                "rank": idx,
                "arxiv_id": arxiv_id,
                "title": title,
                "status": "ok",
                "note": note
            })

        available = [n for n in per_paper_notes if n["status"] == "ok"]
        failed = [n for n in per_paper_notes if n["status"] != "ok"]

        if not available:
            errors = "\n".join([f"- [{x['rank']}] {x['title']} ({x['arxiv_id']}): {x['error']}" for x in failed])
            raise RuntimeError(f"All full-text reads failed.\n{errors}")

        synthesis_payload = [
            {
                "rank": x["rank"],
                "arxiv_id": x["arxiv_id"],
                "title": x["title"],
                "analysis": x["note"]
            }
            for x in available
        ]

        synthesis = self._chat(
            messages=[
                {
                    "role": "system",
                    "content": "你是科研综述助手。请综合多篇精读笔记，输出高质量中文综述。"
                },
                {
                    "role": "user",
                    "content": (
                        f"研究主题：{user_query}\n"
                        f"输出语言：{output_language}\n\n"
                        "请输出 Markdown，包含以下小节：\n"
                        "1) 全文精读总览\n"
                        "2) 逐篇精读笔记（保留每篇创新点与贡献）\n"
                        "3) 横向对比（方法、实验、适用场景）\n"
                        "4) 推荐精读顺序与理由\n"
                        "5) 你建议我下一步重点复现哪2篇（含原因）\n\n"
                        f"逐篇精读输入：\n{json.dumps(synthesis_payload, ensure_ascii=False)}"
                    )
                }
            ],
            max_tokens=3500
        )

        if failed:
            fail_block = "\n".join([
                f"- [{x['rank']}] {x['title']} ({x['arxiv_id']}): {x['error']}"
                for x in failed
            ])
            synthesis += "\n\n## 全文读取失败列表\n\n" + fail_block

        return synthesis

    def _download_and_extract_pdf(self, pdf_url: str) -> str:
        response = self.session.get(pdf_url, timeout=self.config.timeout_seconds)
        if response.status_code != 200:
            raise RuntimeError(f"PDF download failed: {response.status_code}")

        reader = PdfReader(io.BytesIO(response.content))
        text_parts: List[str] = []
        for page in reader.pages:
            page_text = page.extract_text() or ""
            if page_text:
                text_parts.append(page_text)

        full_text = "\n\n".join(text_parts)
        if len(full_text) > self.config.max_pdf_chars:
            full_text = full_text[:self.config.max_pdf_chars]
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

        last_error = None
        for attempt in range(self.config.retries + 1):
            try:
                response = self.session.post(
                    endpoint,
                    headers=headers,
                    json=payload,
                    timeout=self.config.timeout_seconds,
                )
                if response.status_code != 200:
                    raise RuntimeError(
                        f"Qwen API request failed: {response.status_code} {response.text[:500]}"
                    )

                data = response.json()
                choices = data.get("choices", [])
                if not choices:
                    raise RuntimeError(f"Qwen API returned no choices: {data}")
                message = choices[0].get("message", {})
                content = message.get("content")
                if not content:
                    raise RuntimeError(f"Qwen API returned empty content: {data}")
                return content
            except Exception as e:
                last_error = e
                if attempt < self.config.retries:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise last_error

        raise RuntimeError("Unexpected chat failure")

    def _chat_endpoint(self) -> str:
        base = self.config.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"
