"""
PaperBoom CLI

Command-line interface for arXiv paper search, filtering, and Zotero import.
"""

import os
import sys
import yaml
from datetime import datetime
from typing import List, Optional
from pathlib import Path

# Set UTF-8 encoding for Windows
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

import click
from tqdm import tqdm

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))

from search import ArXivSearch
from filter import PaperFilter, FilterConfig
from zotero_client import ZoteroClient, ZoteroConfig
from organizer import PaperOrganizer, OrganizationConfig
from ai_reader_v2 import AIPaperReader, AIReaderConfig


def load_config(config_dir: str = None) -> dict:
    """Load configuration from YAML files."""
    if config_dir is None:
        config_dir = os.path.join(os.path.dirname(__file__), '..', 'config')

    config = {
        'search': {},
        'filter': {},
        'zotero': {},
        'organize': {},
        'output': {}
    }

    settings_path = os.path.join(config_dir, 'settings.yaml')
    if os.path.exists(settings_path):
        with open(settings_path, 'r', encoding='utf-8') as f:
            loaded = yaml.safe_load(f) or {}
            for key in config:
                config[key].update(loaded.get(key, {}))

    return config


def generate_report(
    papers: List[dict],
    results: List[dict],
    keywords: List[str],
    output_path: str
) -> str:
    """Generate a markdown report of the import results."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"paperboom_report_{timestamp}.md"
    filepath = os.path.join(output_path, filename)

    # Calculate statistics
    total_imported = sum(1 for r in results if r.get('success'))
    total_duplicates = sum(1 for r in results if r.get('is_duplicate'))
    total_failed = sum(1 for r in results if not r.get('success') and not r.get('is_duplicate'))

    # Category statistics
    category_counts = {}
    for r in results:
        for cat in r.get('categories', []):
            category_counts[cat] = category_counts.get(cat, 0) + 1

    with open(filepath, 'w', encoding='utf-8') as f:
        f.write("# PaperBoom Import Report\n\n")
        f.write(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        f.write(f"**Keywords:** {', '.join(keywords)}\n\n")

        f.write("## Summary\n\n")
        f.write(f"- 📥 Total papers processed: {len(results)}\n")
        f.write(f"- ✅ Successfully imported: {total_imported}\n")
        f.write(f"- ⏭️  Skipped (duplicates): {total_duplicates}\n")
        f.write(f"- ❌ Failed: {total_failed}\n\n")

        f.write("## Category Distribution\n\n")
        for cat, count in sorted(category_counts.items(), key=lambda x: -x[1]):
            f.write(f"- 📁 **{cat}**: {count} papers\n")

        f.write("\n## Imported Papers\n\n")
        for i, (paper, result) in enumerate(zip(papers, results), 1):
            if result.get('success'):
                f.write(f"### {i}. {paper.get('title', 'Unknown')}\n\n")
                f.write(f"- **Authors:** {', '.join(paper.get('authors', [])[:5])}")
                if len(paper.get('authors', [])) > 5:
                    f.write(f" et al.")
                f.write("\n")
                f.write(f"- **arXiv:** [{paper.get('arxiv_id')}]({paper.get('arxiv_url')})\n")
                f.write(f"- **Categories:** {', '.join(result.get('categories', []))}\n")
                f.write(f"- **Tags:** {', '.join(result.get('tags', []))}\n")
                f.write(f"- **Relevance Score:** {paper.get('relevance_score', 0):.2f}\n\n")
                f.write(f"> {paper.get('abstract', '')[:200]}...\n\n")
                f.write("---\n\n")

    return filepath


def save_ai_report(content: str, keywords: List[str], output_path: str) -> str:
    """Save AI reading report as markdown."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"paperboom_ai_read_{'_'.join(keywords)}_{timestamp}.md"
    safe_filename = filename.replace(" ", "_").replace("/", "_").replace("\\", "_")
    filepath = os.path.join(output_path, safe_filename)
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write("# PaperBoom AI Reading Report\n\n")
        f.write(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        f.write(f"**Keywords:** {', '.join(keywords)}\n\n")
        f.write(content)
    return filepath


@click.group()
@click.version_option(version='0.1.0', prog_name='PaperBoom')
def cli():
    """PaperBoom - arXiv Paper Search and Zotero Import Tool

    Search arXiv for papers by keyword, filter by relevance,
    and automatically import them into Zotero with categorization.
    """
    pass


@cli.command()
@click.argument('keywords', nargs=-1, required=True)
@click.option('--limit', '-n', default=50, help='Maximum number of papers to retrieve')
@click.option('--min-relevance', '-r', default=0.3, help='Minimum relevance score (0.0-1.0)')
@click.option('--collection', '-c', default=None, help='Zotero collection name')
@click.option('--no-import', is_flag=True, help='Search only, do not import to Zotero')
@click.option('--no-organize', is_flag=True, help='Skip automatic categorization')
@click.option('--config-dir', default=None, help='Path to config directory')
@click.option('--output-dir', '-o', default=None, help='Directory for output report')
@click.option('--recent-days', '-d', default=None, type=int, help='Only papers from last N days')
@click.option('--exclude', '-e', multiple=True, help='Keywords to exclude')
def search(
    keywords: tuple,
    limit: int,
    min_relevance: float,
    collection: Optional[str],
    no_import: bool,
    no_organize: bool,
    config_dir: Optional[str],
    output_dir: Optional[str],
    recent_days: Optional[int],
    exclude: tuple
):
    """Search arXiv and optionally import to Zotero.

    KEYWORDS: One or more keywords to search for (e.g., "vision transformer")

    Examples:

        paperboom search vision transformer --limit 100

        paperboom search "deep learning" --min-relevance 0.5 --no-import

        paperboom search NLP BERT --collection "NLP Papers"
    """
    # Load configuration
    config = load_config(config_dir)

    search_limit = min(limit, config['search'].get('max_results_limit', 200))
    delay = config['search'].get('request_delay_seconds', 3)

    # Initialize search
    arxiv_search = ArXivSearch(max_results=search_limit, delay=delay)

    # Build search query
    query = ' '.join(keywords)

    # Search arXiv
    print(f"\n🔍 PaperBoom - arXiv Paper Search")
    print(f"=" * 50)
    print(f"Query: {query}")
    print(f"Max results: {search_limit}")
    print(f"Min relevance: {min_relevance}")

    if recent_days:
        papers = arxiv_search.search_recent(query, days=recent_days, max_results=search_limit)
    else:
        papers = arxiv_search.search(query, max_results=search_limit)

    if not papers:
        click.echo("❌ No papers found.")
        return

    # Filter by relevance
    print(f"\n📊 Filtering by relevance...")
    # Split keywords by space to handle both "EEG sleep" and "EEG,sleep" formats
    keyword_list = query.split()
    filter_config = FilterConfig(
        keywords=keyword_list,
        exclude_keywords=list(exclude) if exclude else None,
        min_relevance=min_relevance
    )
    paper_filter = PaperFilter(filter_config)
    filtered_papers = paper_filter.filter(papers, keywords=keyword_list)

    # Apply exclude keywords
    if exclude:
        filtered_papers = paper_filter.exclude_papers(filtered_papers, list(exclude))

    # Show statistics
    stats = paper_filter.get_statistics(papers, filtered_papers, list(keywords))
    print(f"   Original: {stats['original_count']} → Filtered: {stats['filtered_count']}")
    print(f"   Average relevance: {stats['average_relevance']:.2f}")

    if no_import:
        # Search only mode - just show results
        print(f"\n📄 Top papers:")
        for i, paper in enumerate(filtered_papers[:10], 1):
            print(f"   {i}. {paper['title'][:60]}...")
            print(f"      Authors: {', '.join(paper['authors'][:3])}")
            print(f"      Relevance: {paper.get('relevance_score', 0):.2f}")
            print(f"      arXiv: {paper['arxiv_id']}")
            print()
        return

    # Initialize Zotero client
    print(f"\n📥 Preparing Zotero import...")
    try:
        zotero_config = ZoteroConfig(
            api_key=os.getenv('ZOTERO_API_KEY'),
            user_id=os.getenv('ZOTERO_USER_ID'),
            default_collection=collection or config['zotero'].get('default_collection', 'PaperBoom')
        )
        zotero = ZoteroClient(zotero_config)
    except ValueError as e:
        click.echo(f"❌ {e}")
        click.echo("Please set up your .env file with Zotero credentials.")
        return

    # Get or create collection
    collection_key = None
    collection_name = collection or config['zotero'].get('default_collection', 'PaperBoom')
    if collection_name:
        collection_key = zotero.get_or_create_collection(collection_name)
        print(f"📁 Using collection: {collection_name}")

    # Initialize organizer
    organizer = None
    if not no_organize:
        org_config = OrganizationConfig(
            auto_categorize=True,
            auto_tag=True,
            check_duplicates=config['organize'].get('check_duplicates', True),
            categories_config_path=os.path.join(os.path.dirname(__file__), '..', 'config', 'categories.yaml'),
            tags_config_path=os.path.join(os.path.dirname(__file__), '..', 'config', 'tags.yaml')
        )
        organizer = PaperOrganizer(org_config)

    # Check for existing papers (for duplicate detection)
    existing_papers = []  # Could fetch from Zotero API if needed

    # Process papers
    print(f"\n📥 Importing {len(filtered_papers)} papers to Zotero...")
    results = []

    for paper in tqdm(filtered_papers, desc="Processing"):
        result = {
            'success': False,
            'is_duplicate': False,
            'categories': [],
            'tags': []
        }

        # Check for duplicates and organize
        if organizer:
            org_result = organizer.organize_paper(paper, existing_papers)
            result['is_duplicate'] = org_result['is_duplicate']
            result['categories'] = org_result['categories']
            result['tags'] = org_result['tags']

            if org_result['is_duplicate']:
                print(f"   ⏭️  Skipping duplicate: {paper['title'][:50]}...")
                results.append(result)
                continue

        # Import to Zotero (single target collection for this run)
        import_result = zotero.create_item(paper, collection_key)
        result['success'] = import_result['success']

        if not import_result['success']:
            print(f"   ❌ Failed: {paper['title'][:50]}... - {import_result.get('error', 'Unknown error')}")
        else:
            print(f"   ✅ Imported: {paper['title'][:50]}...")

        results.append(result)
        existing_papers.append(paper)

    # Summary
    print(f"\n{'=' * 50}")
    print(f"📊 Summary:")
    total_success = sum(1 for r in results if r['success'])
    total_duplicates = sum(1 for r in results if r['is_duplicate'])
    total_failed = sum(1 for r in results if not r['success'] and not r['is_duplicate'])

    print(f"   ✅ Imported: {total_success}")
    print(f"   ⏭️  Skipped (duplicates): {total_duplicates}")
    print(f"   ❌ Failed: {total_failed}")

    # Category breakdown
    if not no_organize:
        category_stats = organizer.get_category_statistics(results)
        if category_stats['categories']:
            print(f"\n📁 Categories:")
            for cat, count in sorted(category_stats['categories'].items(), key=lambda x: -x[1]):
                print(f"   {cat}: {count}")

    # Generate report
    if config['output'].get('save_report', True):
        report_dir = output_dir or os.path.join(os.path.dirname(__file__), '..', 'reports')
        os.makedirs(report_dir, exist_ok=True)

        report_path = generate_report(filtered_papers, results, list(keywords), report_dir)
        print(f"\n📝 Report saved: {report_path}")


@cli.command()
def setup():
    """Interactive setup wizard for PaperBoom."""
    click.echo("🔧 PaperBoom Setup Wizard\n")
    click.echo("This will help you configure PaperBoom for use with Zotero.\n")

    # Check for .env file
    env_path = os.path.join(os.path.dirname(__file__), '..', '.env')
    env_example_path = os.path.join(os.path.dirname(__file__), '..', '.env.example')

    if not os.path.exists(env_path):
        click.echo("📝 Creating .env file from template...")
        if os.path.exists(env_example_path):
            import shutil
            shutil.copy(env_example_path, env_path)
            click.echo(f"✅ Created: {env_path}")
        else:
            with open(env_path, 'w') as f:
                f.write("ZOTERO_API_KEY=\nZOTERO_USER_ID=\n")
            click.echo(f"✅ Created: {env_path}")

    click.echo("\n📋 Next steps:")
    click.echo("1. Get your Zotero API key from: https://www.zotero.org/settings/keys")
    click.echo("2. Find your User ID (shown on the API key page)")
    click.echo("3. Edit .env file and add your credentials")
    click.echo("4. Run: paperboom search <your-keywords>")

    # Check for config files
    config_dir = os.path.join(os.path.dirname(__file__), '..', 'config')
    click.echo(f"\n📁 Configuration files in: {config_dir}")
    click.echo("   - categories.yaml: Customize auto-categorization rules")
    click.echo("   - tags.yaml: Customize automatic tag generation")
    click.echo("   - settings.yaml: Global settings")


@cli.command()
@click.option('--config-dir', default=None, help='Path to config directory')
def collections(config_dir: Optional[str]):
    """List Zotero collections."""
    try:
        zotero_config = ZoteroConfig(
            api_key=os.getenv('ZOTERO_API_KEY'),
            user_id=os.getenv('ZOTERO_USER_ID')
        )
        zotero = ZoteroClient(zotero_config)

        collections = zotero.get_collections()
        click.echo(f"\n📁 Zotero Collections ({len(collections)}):")
        for coll in collections:
            name = coll['data']['name']
            click.echo(f"   - {name}")

    except ValueError as e:
        click.echo(f"❌ {e}")


@cli.command()
@click.argument('keywords', nargs=-1, required=True)
@click.option('--limit', '-n', default=30, help='Maximum number of papers to retrieve')
@click.option('--top-k', default=5, help='Number of papers to full-text read (recommended 3-8)')
@click.option('--min-relevance', '-r', default=0.3, help='Minimum relevance score (0.0-1.0)')
@click.option('--focus', default=None, help='Custom focus, e.g. "clinical value, datasets, limitations"')
@click.option('--language', default='zh-CN', help='Output language for AI report, e.g. zh-CN or en')
@click.option('--output-dir', '-o', default=None, help='Directory for AI report output')
@click.option('--recent-days', '-d', default=None, type=int, help='Only papers from last N days')
@click.option('--exclude', '-e', multiple=True, help='Keywords to exclude')
def read(
    keywords: tuple,
    limit: int,
    top_k: int,
    min_relevance: float,
    focus: Optional[str],
    language: str,
    output_dir: Optional[str],
    recent_days: Optional[int],
    exclude: tuple
):
    """Search arXiv and use Qwen to generate an AI reading report."""
    query = ' '.join(keywords)
    print(f"\nPaperBoom - AI Paper Reader")
    print(f"=" * 50)
    print(f"Query: {query}")
    print(f"Retrieve limit: {limit}")
    print(f"AI top-k: {top_k}")

    arxiv_search = ArXivSearch(max_results=limit)
    if recent_days:
        papers = arxiv_search.search_recent(query, days=recent_days, max_results=limit)
    else:
        papers = arxiv_search.search(query, max_results=limit)

    if not papers:
        click.echo("No papers found.")
        return

    keyword_list = query.split()
    filter_config = FilterConfig(
        keywords=keyword_list,
        exclude_keywords=list(exclude) if exclude else None,
        min_relevance=min_relevance
    )
    paper_filter = PaperFilter(filter_config)
    filtered_papers = paper_filter.filter(papers, keywords=keyword_list)

    if exclude:
        filtered_papers = paper_filter.exclude_papers(filtered_papers, list(exclude))

    if not filtered_papers:
        click.echo("No papers left after filtering.")
        return

    selected_papers = filtered_papers[:max(1, top_k)]
    print(f"Sending {len(selected_papers)} papers to AI for reading...")

    qwen_api_key = os.getenv("QWEN_API_KEY")
    qwen_base_url = os.getenv("QWEN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    qwen_model = os.getenv("QWEN_MODEL", "qwen3.5-plus")

    try:
        reader = AIPaperReader(
            AIReaderConfig(
                api_key=qwen_api_key,
                base_url=qwen_base_url,
                model=qwen_model,
                timeout_seconds=int(os.getenv("QWEN_TIMEOUT_SECONDS", "300"))
            )
        )
    except ValueError as e:
        click.echo(f"{e}")
        click.echo("Please set QWEN_API_KEY (and optionally QWEN_BASE_URL / QWEN_MODEL) in .env.")
        return

    try:
        report = reader.analyze_papers_fulltext(
            selected_papers,
            user_query=query,
            focus=focus,
            output_language=language
        )
    except Exception as e:
        click.echo(f"AI reading failed: {e}")
        return

    report_dir = output_dir or os.path.join(os.path.dirname(__file__), '..', 'reports')
    os.makedirs(report_dir, exist_ok=True)
    report_path = save_ai_report(report, list(keywords), report_dir)

    print(f"\nAI reading report saved: {report_path}")


def main():
    """Main entry point."""
    cli()


if __name__ == '__main__':
    main()
