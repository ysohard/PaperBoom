"""
arXiv API Search Module

Searches for papers on arXiv using the official API.
Returns parsed results with title, authors, abstract, DOI, arXiv ID, etc.
"""

import feedparser
import time
import re
from datetime import datetime
from typing import List, Dict, Optional, Any
from urllib.parse import quote


class ArXivSearch:
    """Search and parse papers from arXiv API."""

    BASE_URL = "https://export.arxiv.org/api/query"
    DELAY_SECONDS = 3  # Rate limiting
    MAX_RETRIES = 3

    def __init__(self, max_results: int = 50, delay: float = 3.0):
        self.max_results = max_results
        self.delay = delay
        self._last_request_time: Optional[float] = None

    def search(
        self,
        query: str,
        max_results: Optional[int] = None,
        start: int = 0
    ) -> List[Dict[str, Any]]:
        """
        Search arXiv for papers matching the query.

        Args:
            query: Search query (keywords, author, title, etc.)
            max_results: Maximum number of results to return
            start: Result offset for pagination

        Returns:
            List of paper dictionaries with metadata
        """
        max_results = max_results or self.max_results

        # Rate limiting
        if self._last_request_time:
            elapsed = time.time() - self._last_request_time
            if elapsed < self.delay:
                time.sleep(self.delay - elapsed)

        # Build arXiv query expression and URL.
        # Default to latest-first ordering.
        query_expression = self._build_query_expression(query)
        encoded_query = quote(query_expression, safe=':+()"')
        url = f"{self.BASE_URL}?search_query={encoded_query}&start={start}&max_results={max_results}&sortBy=submittedDate&sortOrder=descending"

        print(f"Searching arXiv for: {query}")

        # Make request with retries
        response = None
        for attempt in range(self.MAX_RETRIES):
            try:
                response = feedparser.parse(url)
                if response and response.entries:
                    break
            except Exception as e:
                if attempt < self.MAX_RETRIES - 1:
                    wait_time = (attempt + 1) * 2
                    print(f"  ⚠️  Request failed, retrying in {wait_time}s... ({attempt + 1}/{self.MAX_RETRIES})")
                    time.sleep(wait_time)
                else:
                    print(f"  ❌ Request failed after {self.MAX_RETRIES} attempts: {e}")
                    return []

        self._last_request_time = time.time()

        # Parse results
        papers = []
        for entry in response.entries:
            paper = self._parse_entry(entry)
            if paper:
                papers.append(paper)

        print(f"Found {len(papers)} papers")
        return papers

    def _build_query_expression(self, query: str) -> str:
        """
        Build a robust arXiv API query expression.

        If advanced arXiv syntax is detected (field operators/boolean logic),
        keep it as-is. Otherwise, build an AND query over all fields to improve
        precision for multi-keyword searches like "EEG sleep".
        """
        q = (query or "").strip()
        if not q:
            return "all:*"

        advanced_patterns = [
            r"\b(?:AND|OR|NOT)\b",
            r"\b(?:ti|au|abs|cat|id|all):",
            r"[()\"]",
        ]
        if any(re.search(pattern, q, re.IGNORECASE) for pattern in advanced_patterns):
            return q

        terms = [term.strip() for term in q.split() if term.strip()]
        if not terms:
            return "all:*"
        if len(terms) == 1:
            return f'all:{terms[0]}'

        return " AND ".join(f'all:{term}' for term in terms)

    def _parse_entry(self, entry: feedparser.FeedParserDict) -> Optional[Dict[str, Any]]:
        """Parse a single arXiv entry."""
        try:
            # Extract arXiv ID
            arxiv_id = self._extract_arxiv_id(entry.id)

            # Extract authors
            authors = [author.name for author in entry.authors] if hasattr(entry, 'authors') else []

            # Extract categories
            categories = [tag.term for tag in entry.tags] if hasattr(entry, 'tags') else []

            # Extract DOI
            doi = None
            for link in entry.links:
                if link.get('type') == 'doi':
                    doi = link.get('href')
                    break

            # Parse publication date
            published = entry.published if hasattr(entry, 'published') else None
            published_year = None
            if published:
                try:
                    parsed_date = datetime.strptime(published, "%Y-%m-%dT%H:%M:%SZ")
                    published_year = parsed_date.year
                except (ValueError, TypeError):
                    pass

            return {
                'title': entry.title,
                'abstract': entry.summary,
                'authors': authors,
                'author_count': len(authors),
                'arxiv_id': arxiv_id,
                'arxiv_url': f"https://arxiv.org/abs/{arxiv_id}",
                'pdf_url': f"https://arxiv.org/pdf/{arxiv_id}.pdf",
                'doi': doi,
                'categories': categories,
                'primary_category': categories[0] if categories else None,
                'published': published,
                'published_year': published_year,
                'arxiv_version': self._extract_version(arxiv_id),
                'comment': entry.get('arxiv_comment', ''),
                'journal_ref': entry.get('arxiv_journal_ref', ''),
                'raw_entry': entry
            }
        except Exception as e:
            print(f"⚠️  Error parsing entry: {e}")
            return None

    def _extract_arxiv_id(self, url: str) -> str:
        """Extract arXiv ID from URL."""
        # Handle both URL formats
        match = re.search(r'/abs/(?:arXiv:)?(\d+\.\d+(?:v\d+)?)', url)
        if match:
            return match.group(1)
        return url.split('/')[-1]

    def _extract_version(self, arxiv_id: str) -> str:
        """Extract version number from arXiv ID."""
        match = re.search(r'v(\d+)$', arxiv_id)
        if match:
            version = int(match.group(1))
            if version == 1:
                return 'v1'
            return f'v{version}'
        return 'v1'

    def search_by_author(self, author: str, max_results: int = 20) -> List[Dict[str, Any]]:
        """Search papers by author name."""
        return self.search(f'au:"{author}"', max_results)

    def search_by_category(self, category: str, max_results: int = 50) -> List[Dict[str, Any]]:
        """Search papers by arXiv category (e.g., cs.CV, cs.LG)."""
        return self.search(f"cat:{category}", max_results)

    def search_recent(self, query: str, days: int = 7, max_results: int = 50) -> List[Dict[str, Any]]:
        """Search for recent papers within the last N days."""
        # arXiv doesn't support date range in API directly
        # We fetch and filter locally
        papers = self.search(query, max_results * 2)  # Fetch more to filter

        cutoff_date = datetime.now().timestamp() - (days * 24 * 60 * 60)
        recent_papers = []

        for paper in papers:
            if paper.get('published'):
                try:
                    pub_time = datetime.strptime(paper['published'], "%Y-%m-%dT%H:%M:%SZ").timestamp()
                    if pub_time >= cutoff_date:
                        recent_papers.append(paper)
                except (ValueError, TypeError):
                    continue

        return recent_papers[:max_results]


if __name__ == "__main__":
    # Example usage
    search = ArXivSearch(max_results=5)
    papers = search.search("vision transformer")

    for i, paper in enumerate(papers, 1):
        print(f"\n{i}. {paper['title']}")
        print(f"   Authors: {', '.join(paper['authors'][:3])}{'...' if len(paper['authors']) > 3 else ''}")
        print(f"   arXiv: {paper['arxiv_id']}")
        print(f"   Categories: {', '.join(paper['categories'][:3])}")
