"""
PaperBoom - arXiv Paper Search and Zotero Import Tool

Search arXiv for papers by keyword, filter by relevance,
and automatically import them into Zotero with categorization.
"""

from .search import ArXivSearch
from .filter import PaperFilter, FilterConfig
from .zotero_client import ZoteroClient, ZoteroConfig
from .organizer import PaperOrganizer, OrganizationConfig

__version__ = '0.1.0'
__all__ = [
    'ArXivSearch',
    'PaperFilter',
    'FilterConfig',
    'ZoteroClient',
    'ZoteroConfig',
    'PaperOrganizer',
    'OrganizationConfig',
]
