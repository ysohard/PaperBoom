"""
Zotero API Client Module

Handles all interactions with Zotero API:
- Create/update items
- Manage collections
- Add tags
- Check for duplicates
"""

import os
import time
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass
from dotenv import load_dotenv

# Load environment variables
load_dotenv()


@dataclass
class ZoteroConfig:
    """Zotero API configuration."""
    api_key: str
    user_id: str
    default_collection: str = "PaperBoom"
    batch_size: int = 50
    create_collection_if_not_exists: bool = True


class ZoteroClient:
    """Client for Zotero Web API."""

    API_BASE = "https://api.zotero.org"

    def __init__(self, config: Optional[ZoteroConfig] = None):
        if config is None:
            # Load from environment
            api_key = os.getenv("ZOTERO_API_KEY")
            user_id = os.getenv("ZOTERO_USER_ID")

            if not api_key or not user_id:
                raise ValueError(
                    "Zotero API credentials not found. "
                    "Please set ZOTERO_API_KEY and ZOTERO_USER_ID in your .env file."
                )

            config = ZoteroConfig(
                api_key=api_key,
                user_id=user_id,
                default_collection=os.getenv("ZOTERO_DEFAULT_COLLECTION", "PaperBoom")
            )

        self.config = config
        self._collection_cache: Dict[str, str] = {}  # name -> key mapping

    def create_item(self, paper: Dict[str, Any], collection_key: Optional[str] = None) -> Dict[str, Any]:
        """
        Create a Zotero item from a paper dictionary.

        Args:
            paper: Paper metadata dictionary
            collection_key: Optional collection key to add item to

        Returns:
            Response data from Zotero API
        """
        import requests

        # Map paper to Zotero item format
        item = self._paper_to_zotero_item(paper)

        # Add to collection if specified
        if collection_key:
            item['collections'] = [collection_key]

        # Make API request with retries
        url = f"{self.API_BASE}/users/{self.config.user_id}/items"
        headers = {
            'Zotero-API-Key': self.config.api_key,
            'Content-Type': 'application/json'
        }

        max_retries = 3
        response = None
        for attempt in range(max_retries):
            try:
                response = requests.post(url, headers=headers, json=[item])
                break
            except (requests.exceptions.SSLError, requests.exceptions.ConnectionError) as e:
                if attempt < max_retries - 1:
                    wait_time = (attempt + 1) * 2
                    print(f"  ⚠️  Network error, retrying in {wait_time}s... ({attempt + 1}/{max_retries})")
                    time.sleep(wait_time)
                else:
                    return {
                        'success': False,
                        'error': f'Network error after {max_retries} attempts: {e}',
                        'status_code': 0
                    }

        if response is None:
            return {
                'success': False,
                'error': 'No response received',
                'status_code': 0
            }

        if response.status_code == 200:
            result = response.json()
            # Handle Zotero API response format
            # Response contains 'success', 'successful', 'failed', 'unchanged' keys
            # 'success' contains simple key mapping: {'0': 'ITEM_KEY'}
            # 'successful' contains full item data
            item_key = None

            # Try to get key from 'success' (simple format)
            success = result.get('success', {})
            for key in success.keys():
                val = success[key]
                if isinstance(val, str):
                    item_key = val
                elif isinstance(val, dict):
                    item_key = val.get('key')
                break

            return {
                'success': True,
                'key': item_key,
                'response': result
            }
        else:
            return {
                'success': False,
                'error': response.text,
                'status_code': response.status_code
            }

    def create_items_batch(
        self,
        papers: List[Dict[str, Any]],
        collection_key: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Create multiple Zotero items in batches.

        Args:
            papers: List of paper dictionaries
            collection_key: Optional collection key

        Returns:
            List of results for each paper
        """
        import requests
        from tqdm import tqdm

        results = []
        batches = [
            papers[i:i + self.config.batch_size]
            for i in range(0, len(papers), self.config.batch_size)
        ]

        print(f"📥 Importing {len(papers)} papers in {len(batches)} batches...")

        for batch in tqdm(batches, desc="Batches"):
            items = [self._paper_to_zotero_item(paper) for paper in batch]

            # Add to collection
            if collection_key:
                for item in items:
                    item['collections'] = [collection_key]

            # Make API request
            url = f"{self.API_BASE}/users/{self.config.user_id}/items"
            headers = {
                'Zotero-API-Key': self.config.api_key,
                'Content-Type': 'application/json'
            }

            response = requests.post(url, headers=headers, json=items)

            if response.status_code == 200:
                result = response.json()
                for idx, key in enumerate(result.get('success', {}).keys()):
                    results.append({
                        'success': True,
                        'paper_title': batch[int(key)]['title'],
                        'zotero_key': result['success'][key].get('key')
                    })
            else:
                # Batch failed, try individually
                for paper in batch:
                    result = self.create_item(paper, collection_key)
                    results.append({
                        'success': result['success'],
                        'paper_title': paper['title'],
                        'error': result.get('error')
                    })

        return results

    def _paper_to_zotero_item(self, paper: Dict[str, Any]) -> Dict[str, Any]:
        """Convert paper dictionary to Zotero item format."""
        item = {
            'itemType': 'journalArticle',
            'title': paper.get('title', ''),
            'abstractNote': paper.get('abstract', ''),
            'creators': [],
            'date': paper.get('published', '')[:10] if paper.get('published') else '',
            'DOI': paper.get('doi', ''),
            'url': paper.get('arxiv_url', ''),
            'accessDate': self._get_current_iso_date(),
            'libraryCatalog': 'arXiv',
            'extra': f'arXiv: {paper.get("arxiv_id", "")}',
            'tags': []
        }

        # Add authors
        for author_name in paper.get('authors', []):
            item['creators'].append({
                'creatorType': 'author',
                'firstName': '',
                'lastName': author_name
            })

        # Add arXiv categories as tags
        for category in paper.get('categories', []):
            item['tags'].append({'tag': f'arxiv:{category}', 'type': 1})

        # Add relevance score if available
        if paper.get('relevance_score'):
            item['extra'] += f'\nRelevance: {paper["relevance_score"]:.2f}'

        return item

    def _get_current_iso_date(self) -> str:
        """Get current date in ISO format."""
        from datetime import datetime
        return datetime.now().strftime("%Y-%m-%dT%H:%M:%SZ")

    def get_collections(self) -> List[Dict[str, Any]]:
        """Get all collections from Zotero."""
        import requests

        url = f"{self.API_BASE}/users/{self.config.user_id}/collections"
        headers = {'Zotero-API-Key': self.config.api_key}

        response = requests.get(url, headers=headers)
        if response.status_code == 200:
            return response.json()
        return []

    def get_collection_items(self, collection_key: str, limit: int = 200) -> List[Dict[str, Any]]:
        """Get items in a specific collection key."""
        import requests

        all_items: List[Dict[str, Any]] = []
        start = 0
        page_size = 100
        headers = {'Zotero-API-Key': self.config.api_key}

        while len(all_items) < limit:
            batch_limit = min(page_size, limit - len(all_items))
            url = f"{self.API_BASE}/users/{self.config.user_id}/collections/{collection_key}/items"
            response = requests.get(url, headers=headers, params={'start': start, 'limit': batch_limit})
            if response.status_code != 200:
                break
            items = response.json()
            if not items:
                break
            all_items.extend(items)
            if len(items) < batch_limit:
                break
            start += len(items)

        return all_items

    def get_collection_by_name(
        self,
        name: str,
        parent_collection: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """Find a collection by name (optionally under a specific parent)."""
        collections = self.get_collections()
        for collection in collections:
            data = collection.get('data', {})
            if data.get('name') != name:
                continue
            if parent_collection is None:
                if not data.get('parentCollection'):
                    return collection
            else:
                if data.get('parentCollection') == parent_collection:
                    return collection
        return None

    def create_collection(self, name: str, parent_collection: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """
        Create a new collection.

        Args:
            name: Collection name
            parent_collection: Optional parent collection key

        Returns:
            Created collection data
        """
        import requests

        item = {'name': name}
        if parent_collection:
            item['parentCollection'] = parent_collection

        url = f"{self.API_BASE}/users/{self.config.user_id}/collections"
        headers = {
            'Zotero-API-Key': self.config.api_key,
            'Content-Type': 'application/json'
        }

        response = requests.post(url, headers=headers, json=[item])
        if response.status_code == 200:
            result = response.json()
            # Handle both dict and list responses
            if isinstance(result, list) and len(result) > 0:
                return result[0].get('data', {})
            elif isinstance(result, dict):
                # Response has 'success' (simple keys) and 'successful' (full data)
                successful = result.get('successful', {})
                if successful:
                    for key in successful.keys():
                        return successful[key].get('data', {})
                # Fallback to 'success' if 'successful' not present
                success = result.get('success', {})
                for key in success.keys():
                    val = success[key]
                    if isinstance(val, dict):
                        return val.get('data', {})
        return None

    def get_or_create_collection(self, name: str, parent_collection: Optional[str] = None) -> str:
        """
        Get collection key by name, or create if it doesn't exist.

        Returns:
            Collection key
        """
        cache_key = f"{parent_collection or 'ROOT'}::{name}"

        # Check cache first
        if cache_key in self._collection_cache:
            return self._collection_cache[cache_key]

        # Try to find existing collection
        collection = self.get_collection_by_name(name, parent_collection=parent_collection)
        if collection:
            key = collection['key']
            self._collection_cache[cache_key] = key
            return key

        # Create new collection
        if self.config.create_collection_if_not_exists:
            print(f"📁 Creating collection: {name}")
            collection = self.create_collection(name, parent_collection=parent_collection)
            if collection:
                key = collection['key']
                self._collection_cache[cache_key] = key
                return key

        # Return default collection if creation failed
        if name != self.config.default_collection:
            return self.get_or_create_collection(self.config.default_collection)
        raise RuntimeError(f"Unable to get or create collection: {name}")

    def check_duplicate(self, paper: Dict[str, Any], fields: List[str] = None) -> bool:
        """
        Check if a paper already exists in Zotero.

        Args:
            paper: Paper dictionary
            fields: Fields to check for duplicates (doi, arxiv_id, title)

        Returns:
            True if duplicate found
        """
        import requests

        fields = fields or ['doi', 'arxiv_id', 'title']
        user_id = self.config.user_id

        # Check by DOI
        if 'doi' in fields and paper.get('doi'):
            url = f"{self.API_BASE}/users/{user_id}/items?q={paper['doi']}&limit=1"
            headers = {'Zotero-API-Key': self.config.api_key}
            response = requests.get(url, headers=headers)
            if response.status_code == 200 and response.json():
                return True

        # Check by arXiv ID
        if 'arxiv_id' in fields and paper.get('arxiv_id'):
            url = f"{self.API_BASE}/users/{user_id}/items?q={paper['arxiv_id']}&limit=1"
            headers = {'Zotero-API-Key': self.config.api_key}
            response = requests.get(url, headers=headers)
            if response.status_code == 200 and response.json():
                return True

        # Check by exact title match
        if 'title' in fields and paper.get('title'):
            url = f"{self.API_BASE}/users/{user_id}/items?q={paper['title']}&limit=1"
            headers = {'Zotero-API-Key': self.config.api_key}
            response = requests.get(url, headers=headers)
            if response.status_code == 200:
                items = response.json()
                for item in items:
                    if item.get('data', {}).get('title') == paper['title']:
                        return True

        return False

    def add_tags_to_item(self, item_key: str, tags: List[str]) -> bool:
        """
        Add tags to an existing Zotero item.

        Args:
            item_key: Zotero item key
            tags: List of tags to add

        Returns:
            True if successful
        """
        import requests

        url = f"{self.API_BASE}/users/{self.config.user_id}/items/{item_key}"
        headers = {
            'Zotero-API-Key': self.config.api_key,
            'Zotero-Version': '3',
            'Content-Type': 'application/json'
        }

        # First get current item
        response = requests.get(url, headers=headers)
        if response.status_code != 200:
            return False

        item = response.json()
        current_version = response.headers.get('Last-Modified-Version')

        # Add new tags
        existing_tags = item.get('data', {}).get('tags', [])
        existing_tag_names = {t.get('tag') for t in existing_tags}

        for tag in tags:
            if tag not in existing_tag_names:
                existing_tags.append({'tag': tag, 'type': 1})

        # Update item
        item['data']['tags'] = existing_tags
        headers['If-Unmodified-Since-Version'] = current_version

        response = requests.put(url, headers=headers, json=[item])
        return response.status_code == 200


if __name__ == "__main__":
    # Example usage (requires .env file with credentials)
    try:
        client = ZoteroClient()
        print("✅ Zotero client initialized successfully")

        # List collections
        collections = client.get_collections()
        print(f"📁 Found {len(collections)} collections")

    except ValueError as e:
        print(f"⚠️  {e}")
        print("Please copy .env.example to .env and fill in your credentials")
