"""
Paper Filtering Module

Filters and ranks papers based on relevance to input keywords.
Supports multiple filtering strategies.
"""

import re
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass


@dataclass
class FilterConfig:
    """Configuration for paper filtering."""
    min_relevance: float = 0.3
    keywords: List[str] = None
    exclude_keywords: List[str] = None
    min_year: Optional[int] = None
    max_year: Optional[int] = None
    require_pdf: bool = False

    def __post_init__(self):
        if self.keywords is None:
            self.keywords = []


class PaperFilter:
    """Filter and rank papers by relevance."""

    def __init__(self, config: Optional[FilterConfig] = None):
        self.config = config or FilterConfig()

    def filter(
        self,
        papers: List[Dict[str, Any]],
        keywords: Optional[List[str]] = None,
        min_relevance: Optional[float] = None
    ) -> List[Dict[str, Any]]:
        """
        Filter papers by relevance to keywords.

        Args:
            papers: List of paper dictionaries
            keywords: Keywords to match against
            min_relevance: Minimum relevance score (0.0 - 1.0)

        Returns:
            Filtered list of papers sorted by relevance
        """
        keywords = keywords or self.config.keywords
        min_relevance = min_relevance if min_relevance is not None else self.config.min_relevance

        if not keywords:
            print("⚠️  No keywords provided, skipping relevance filtering")
            return papers

        # Calculate relevance scores
        scored_papers = []
        for paper in papers:
            score, details = self._calculate_relevance(paper, keywords)
            if score >= min_relevance:
                paper['relevance_score'] = score
                paper['relevance_details'] = details
                scored_papers.append(paper)

        # Sort by relevance (highest first)
        scored_papers.sort(key=lambda x: x['relevance_score'], reverse=True)

        return scored_papers

    def filter_all_matching(
        self,
        papers: List[Dict[str, Any]],
        keywords: Optional[List[str]] = None,
        min_relevance: Optional[float] = 0.01
    ) -> List[Dict[str, Any]]:
        """
        Filter papers - keep any paper that has at least one keyword match.
        Uses very low threshold to include all relevant papers.
        """
        return self.filter(papers, keywords, min_relevance=min_relevance)

    def _calculate_relevance(
        self,
        paper: Dict[str, Any],
        keywords: List[str]
    ) -> Tuple[float, Dict[str, Any]]:
        """
        Calculate relevance score for a paper.
        A paper matches if ANY keyword is found in title or abstract.

        Returns:
            Tuple of (score, details dict)
        """
        keywords = [k.lower().strip() for k in keywords if k.strip()]
        if not keywords:
            return 0.0, {}

        # Get paper fields to search
        title = (paper.get('title') or '').lower()
        abstract = (paper.get('abstract') or '').lower()
        authors = [a.lower() for a in paper.get('authors', [])]
        categories = [c.lower() for c in paper.get('categories', [])]

        details = {
            'title_matches': [],
            'abstract_matches': [],
            'author_matches': [],
            'category_matches': [],
            'keyword_coverage': 0.0
        }

        total_weight = 0.0
        max_possible_weight = 0.0

        # Combined text for searching
        text = f"{title} {abstract}"

        for keyword in keywords:
            keyword = keyword.strip()
            if not keyword:
                continue

            max_possible_weight += 3  # Base weight per keyword

            # Check if keyword matches anywhere in text
            if self._contains_keyword(text, keyword):
                # Title match gets highest weight
                if self._contains_keyword(title, keyword):
                    details['title_matches'].append(keyword)
                    total_weight += 1.5
                # Abstract match gets medium weight
                elif self._contains_keyword(abstract, keyword):
                    details['abstract_matches'].append(keyword)
                    total_weight += 1.0

                # Also check categories
                if any(self._contains_keyword(cat, keyword) for cat in categories):
                    details['category_matches'].append(keyword)
                    total_weight += 0.5
            else:
                # Keyword not found in title or abstract
                # Still give partial credit if in category
                if any(self._contains_keyword(cat, keyword) for cat in categories):
                    details['category_matches'].append(keyword)
                    total_weight += 0.5

        # Calculate coverage
        all_matches = set(
            details['title_matches'] +
            details['abstract_matches'] +
            details['category_matches'] +
            details['author_matches']
        )
        details['keyword_coverage'] = len(all_matches) / len(keywords) if keywords else 0

        # Normalize score - if ANY keyword matched in title or abstract, give decent score
        if details['title_matches'] or details['abstract_matches']:
            # Score based on how many keywords matched
            score = len(all_matches) / len(keywords)
        else:
            score = total_weight / max_possible_weight if max_possible_weight > 0 else 0

        score = min(1.0, score)  # Cap at 1.0

        return score, details

    def _contains_keyword(self, text: str, keyword: str) -> bool:
        """
        Keyword matcher that avoids accidental substring hits.
        Example: 'eeg' should not match 'steering'.
        """
        text = (text or "").lower()
        keyword = (keyword or "").lower().strip()
        if not keyword:
            return False

        if re.fullmatch(r"[a-z0-9_-]+", keyword):
            pattern = rf"(?<![a-z0-9]){re.escape(keyword)}(?![a-z0-9])"
            return re.search(pattern, text) is not None

        return keyword in text

    def exclude_papers(
        self,
        papers: List[Dict[str, Any]],
        exclude_keywords: List[str]
    ) -> List[Dict[str, Any]]:
        """Remove papers matching exclude keywords."""
        if not exclude_keywords:
            return papers

        filtered = []
        for paper in papers:
            text = f"{paper.get('title', '')} {paper.get('abstract', '')}".lower()
            if not any(ex.lower() in text for ex in exclude_keywords):
                filtered.append(paper)

        return filtered

    def filter_by_year(
        self,
        papers: List[Dict[str, Any]],
        min_year: Optional[int] = None,
        max_year: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """Filter papers by publication year."""
        filtered = []
        for paper in papers:
            year = paper.get('published_year')
            if year is None:
                continue  # Keep papers with unknown year
            if min_year and year < min_year:
                continue
            if max_year and year > max_year:
                continue
            filtered.append(paper)
        return filtered

    def get_statistics(
        self,
        original: List[Dict[str, Any]],
        filtered: List[Dict[str, Any]],
        keywords: List[str]
    ) -> Dict[str, Any]:
        """Generate filtering statistics."""
        excluded_count = len(original) - len(filtered)

        # Analyze match distribution
        title_match_count = sum(1 for p in filtered if p.get('relevance_details', {}).get('title_matches'))
        abstract_match_count = sum(1 for p in filtered if p.get('relevance_details', {}).get('abstract_matches'))

        avg_score = sum(p.get('relevance_score', 0) for p in filtered) / len(filtered) if filtered else 0

        return {
            'original_count': len(original),
            'filtered_count': len(filtered),
            'excluded_count': excluded_count,
            'exclusion_rate': excluded_count / len(original) if original else 0,
            'title_matches': title_match_count,
            'abstract_matches': abstract_match_count,
            'average_relevance': avg_score,
            'keywords_used': keywords
        }


if __name__ == "__main__":
    # Example usage
    filter_config = FilterConfig(keywords=["vision", "transformer"], min_relevance=0.3)
    paper_filter = PaperFilter(filter_config)

    # Mock paper for testing
    test_paper = {
        'title': 'Vision Transformer: A Survey',
        'abstract': 'We present a comprehensive survey of vision transformers...',
        'authors': ['John Doe'],
        'categories': ['cs.CV']
    }

    score, details = paper_filter._calculate_relevance(test_paper, ['vision', 'transformer'])
    print(f"Relevance Score: {score:.2f}")
    print(f"Details: {details}")
