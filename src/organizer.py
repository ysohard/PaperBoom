"""
Paper Organization Module

Automatically organizes papers in Zotero:
- Categorization based on keywords and arXiv categories
- Automatic tag generation
- Duplicate detection
"""

import os
import yaml
from typing import List, Dict, Any, Optional, Tuple, Set
from dataclasses import dataclass, field


@dataclass
class OrganizationConfig:
    """Configuration for paper organization."""
    auto_categorize: bool = True
    auto_tag: bool = True
    check_duplicates: bool = True
    duplicate_check_fields: List[str] = field(default_factory=lambda: ['doi', 'arxiv_id', 'title'])
    categories_config_path: Optional[str] = None
    tags_config_path: Optional[str] = None


class PaperOrganizer:
    """Organizes papers with automatic categorization and tagging."""

    def __init__(self, config: Optional[OrganizationConfig] = None):
        self.config = config or OrganizationConfig()
        self._categories_cache: List[Dict[str, Any]] = []
        self._tags_config: Dict[str, Any] = {}
        self._load_configs()

    def _load_configs(self):
        """Load category and tag configurations from YAML files."""
        # Load categories
        if self.config.categories_config_path and os.path.exists(self.config.categories_config_path):
            with open(self.config.categories_config_path, 'r', encoding='utf-8') as f:
                data = yaml.safe_load(f)
                self._categories_cache = data.get('categories', [])

        # Load tags config
        if self.config.tags_config_path and os.path.exists(self.config.tags_config_path):
            with open(self.config.tags_config_path, 'r', encoding='utf-8') as f:
                self._tags_config = yaml.safe_load(f) or {}

    def categorize(self, paper: Dict[str, Any]) -> List[str]:
        """
        Determine which categories a paper belongs to.

        Args:
            paper: Paper dictionary

        Returns:
            List of category names
        """
        if not self.config.auto_categorize or not self._categories_cache:
            return []

        categories = []
        title = (paper.get('title') or '').lower()
        abstract = (paper.get('abstract') or '').lower()
        paper_categories = [c.lower() for c in paper.get('categories', [])]
        text = f"{title} {abstract}"

        for category in self._categories_cache:
            cat_name = category.get('name', '')
            keywords = [k.lower() for k in category.get('keywords', [])]
            arxiv_cats = [c.lower() for c in category.get('arxiv_categories', [])]

            # Match by arXiv category
            if any(ac in paper_categories for ac in arxiv_cats):
                categories.append(cat_name)
                continue

            # Match by keywords
            if keywords and any(kw in text for kw in keywords):
                categories.append(cat_name)

        # Default to General AI if no match and it exists
        if not categories:
            for cat in self._categories_cache:
                if cat.get('name') == 'General AI':
                    categories.append('General AI')
                    break

        return categories

    def generate_tags(self, paper: Dict[str, Any]) -> List[str]:
        """
        Generate automatic tags for a paper.

        Args:
            paper: Paper dictionary

        Returns:
            List of tag strings
        """
        if not self.config.auto_tag:
            return []

        tags = []

        # Apply auto_tags rules
        auto_tags_rules = self._tags_config.get('auto_tags', [])
        for rule in auto_tags_rules:
            rule_type = rule.get('type')
            field_name = rule.get('field')

            if rule_type == 'arxiv_category':
                # Add arXiv category tags
                primary_cat = paper.get('primary_category')
                if primary_cat:
                    fmt = rule.get('format', 'area:{value}')
                    tags.append(fmt.format(value=primary_cat))

            elif rule_type == 'year':
                year = paper.get('published_year')
                if year:
                    fmt = rule.get('format', 'year:{}')
                    tags.append(fmt.format(year))

            elif rule_type == 'team_size':
                author_count = paper.get('author_count', 1)
                for cond_rule in rule.get('rules', []):
                    condition = cond_rule.get('condition', '')
                    tag = cond_rule.get('tag')
                    if self._evaluate_condition(author_count, condition):
                        if tag:
                            tags.append(tag)
                        break

            elif rule_type == 'version':
                version = paper.get('arxiv_version', 'v1')
                for cond_rule in rule.get('rules', []):
                    condition = cond_rule.get('condition', '')
                    tag = cond_rule.get('tag')
                    if condition == 'default':
                        if tag:
                            tags.append(tag)
                        break
                    elif version == condition:
                        if tag:
                            tags.append(tag)
                        break

            elif rule_type == 'citation_impact':
                citation_count = paper.get('citation_count', 0)
                for cond_rule in rule.get('rules', []):
                    condition = cond_rule.get('condition', '')
                    tag = cond_rule.get('tag')
                    if self._evaluate_condition(citation_count, condition):
                        if tag:
                            tags.append(tag)
                        break

        # Apply keyword-based tags
        keyword_tags = self._tags_config.get('keyword_tags', [])
        title = (paper.get('title') or '').lower()
        abstract = (paper.get('abstract') or '').lower()
        text = f"{title} {abstract}"

        for kw_rule in keyword_tags:
            keywords = [k.lower() for k in kw_rule.get('keywords', [])]
            tag = kw_rule.get('tag')
            if keywords and any(kw in text for kw in keywords) and tag:
                tags.append(tag)

        # Add relevance-based tags
        relevance = paper.get('relevance_score', 0)
        if relevance >= 0.8:
            tags.append('highly-relevant')
        elif relevance >= 0.5:
            tags.append('moderately-relevant')

        return list(set(tags))  # Remove duplicates

    def _evaluate_condition(self, value: Any, condition: str) -> bool:
        """Evaluate a condition string against a value."""
        try:
            # Handle comparison operators
            if '>=' in condition:
                threshold = int(condition.replace('>=', '').strip())
                return value >= threshold
            elif '<=' in condition:
                threshold = int(condition.replace('<=', '').strip())
                return value <= threshold
            elif '>' in condition:
                threshold = int(condition.replace('>', '').strip())
                return value > threshold
            elif '<' in condition:
                threshold = int(condition.replace('<', '').strip())
                return value < threshold
            elif '==' in condition or '=' in condition:
                threshold = condition.replace('==', '').replace('=', '').strip()
                return str(value) == threshold
            else:
                # Default: treat as equality
                return str(value) == condition
        except (ValueError, TypeError):
            return False

    def check_duplicate(
        self,
        paper: Dict[str, Any],
        existing_papers: List[Dict[str, Any]]
    ) -> Tuple[bool, Optional[Dict[str, Any]]]:
        """
        Check if a paper is a duplicate of any existing paper.

        Args:
            paper: Paper to check
            existing_papers: List of existing papers

        Returns:
            Tuple of (is_duplicate, matching_paper)
        """
        if not self.config.check_duplicates:
            return False, None

        fields = self.config.duplicate_check_fields

        for existing in existing_papers:
            # Check DOI
            if 'doi' in fields and paper.get('doi') and existing.get('doi'):
                if paper['doi'] == existing['doi']:
                    return True, existing

            # Check arXiv ID
            if 'arxiv_id' in fields and paper.get('arxiv_id') and existing.get('arxiv_id'):
                if paper['arxiv_id'] == existing['arxiv_id']:
                    return True, existing

            # Check title (exact or high similarity)
            if 'title' in fields and paper.get('title') and existing.get('title'):
                if self._titles_match(paper['title'], existing['title']):
                    return True, existing

        return False, None

    def _titles_match(self, title1: str, title2: str) -> bool:
        """Check if two titles match (exact or high similarity)."""
        # Exact match
        if title1.lower().strip() == title2.lower().strip():
            return True

        # Normalize and check
        def normalize(t):
            t = t.lower()
            t = ''.join(c for c in t if c.isalnum() or c.isspace())
            t = ' '.join(t.split())
            return t

        return normalize(title1) == normalize(title2)

    def organize_paper(
        self,
        paper: Dict[str, Any],
        existing_papers: List[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Full organization pipeline for a single paper.

        Args:
            paper: Paper dictionary
            existing_papers: Optional list for duplicate checking

        Returns:
            Organization result with categories, tags, and duplicate info
        """
        existing_papers = existing_papers or []

        result = {
            'paper': paper,
            'is_duplicate': False,
            'duplicate_of': None,
            'categories': [],
            'tags': []
        }

        # Check for duplicates
        if existing_papers:
            is_dup, dup_paper = self.check_duplicate(paper, existing_papers)
            result['is_duplicate'] = is_dup
            result['duplicate_of'] = dup_paper

        if not result['is_duplicate']:
            # Categorize
            result['categories'] = self.categorize(paper)

            # Generate tags
            result['tags'] = self.generate_tags(paper)

        return result

    def organize_batch(
        self,
        papers: List[Dict[str, Any]],
        existing_papers: List[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """
        Organize a batch of papers.

        Args:
            papers: List of papers to organize
            existing_papers: List of existing papers for duplicate checking

        Returns:
            List of organization results
        """
        existing_papers = existing_papers or []
        results = []

        for paper in papers:
            result = self.organize_paper(paper, existing_papers)
            results.append(result)
            # Add this paper to existing for future duplicate checks
            existing_papers.append(paper)

        return results

    def get_category_statistics(self, results: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Generate statistics about categorization results."""
        category_counts: Dict[str, int] = {}
        tag_counts: Dict[str, int] = {}

        for result in results:
            if result['is_duplicate']:
                continue

            for cat in result.get('categories', []):
                category_counts[cat] = category_counts.get(cat, 0) + 1

            for tag in result.get('tags', []):
                tag_counts[tag] = tag_counts.get(tag, 0) + 1

        return {
            'total_papers': len(results),
            'duplicates': sum(1 for r in results if r['is_duplicate']),
            'categorized': sum(1 for r in results if r['categories']),
            'categories': category_counts,
            'tags': tag_counts
        }


if __name__ == "__main__":
    # Example usage
    config = OrganizationConfig(
        categories_config_path='config/categories.yaml',
        tags_config_path='config/tags.yaml'
    )
    organizer = PaperOrganizer(config)

    test_paper = {
        'title': 'Vision Transformer: A Comprehensive Survey',
        'abstract': 'This paper presents a survey of vision transformers for image classification...',
        'authors': ['John Doe', 'Jane Smith'],
        'author_count': 2,
        'categories': ['cs.CV'],
        'primary_category': 'cs.CV',
        'published_year': 2026,
        'arxiv_version': 'v1',
        'relevance_score': 0.85
    }

    result = organizer.organize_paper(test_paper)
    print(f"Categories: {result['categories']}")
    print(f"Tags: {result['tags']}")
