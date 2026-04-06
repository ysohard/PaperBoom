# PaperBoom

🔍 **arXiv Paper Search and Zotero Import Tool**

PaperBoom automatically searches arXiv for papers by keyword, filters by relevance, and imports them into Zotero with automatic categorization and tagging.

## Features

- 🔍 **Smart Search**: Search arXiv with multiple keywords
- 📊 **Relevance Filtering**: Automatically rank papers by relevance to your keywords
- 📁 **Auto-Categorization**: Papers are sorted into collections based on topic (CV, NLP, ML, RL, etc.)
- 🏷️ **Auto-Tagging**: Generate tags based on arXiv category, year, team size, and keywords
- ⏭️ **Duplicate Detection**: Skip papers already in your Zotero library
- 📝 **Reports**: Generate markdown reports of imported papers

## Installation

```bash
# Clone or download this project
cd paperboom

# Install dependencies
pip install -r requirements.txt

# Copy environment template
cp .env.example .env
```

## Setup

### 1. Configure Zotero Credentials

1. Get your API key from: https://www.zotero.org/settings/keys
2. Find your User ID (shown on the API key page)
3. Edit `.env` file and add your credentials:

```bash
ZOTERO_API_KEY=your_api_key_here
ZOTERO_USER_ID=your_user_id_here
```

### 2. Run Setup Wizard

```bash
python main.py setup
```

## Usage

### Basic Search

```bash
# Search and import papers
python main.py search "vision transformer"

# Multiple keywords
python main.py search "deep learning" "medical imaging"

# Limit results
python main.py search "reinforcement learning" --limit 100

# Set minimum relevance threshold (0.0-1.0)
python main.py search "NLP" --min-relevance 0.5
```

### Search Options

```bash
# Search only (no import)
python main.py search "your keywords" --no-import

# Specify Zotero collection
python main.py search "GAN" --collection "Generative Models"

# Recent papers only (last N days)
python main.py search "diffusion models" --recent-days 30

# Exclude keywords
python main.py search "transformer" --exclude "survey" "review"

# Disable auto-categorization
python main.py search "test" --no-organize
```

### Other Commands

```bash
# List Zotero collections
python main.py collections

# Start Web App
python web_main.py
# open http://127.0.0.1:8000
# In web UI, you can enter Qwen API Key in the form (temporary per request)

# Or via helper script
paperboom.bat web

# Show help
python main.py --help
python main.py search --help
```

## Configuration

### Categories (`config/categories.yaml`)

Define how papers are categorized based on keywords and arXiv categories:

```yaml
categories:
  - name: "Computer Vision"
    keywords:
      - "image"
      - "vision"
      - "detection"
      - "segmentation"
    arxiv_categories:
      - "cs.CV"
```

### Tags (`config/tags.yaml`)

Configure automatic tag generation:

```yaml
auto_tags:
  - type: "arxiv_category"
    format: "area:{value}"
  - type: "year"
    format: "year:{}"
```

### Global Settings (`config/settings.yaml`)

```yaml
search:
  default_max_results: 50
  request_delay_seconds: 3

filter:
  default_min_relevance: 0.3

zotero:
  default_collection: "PaperBoom"
  batch_size: 50
```

## Output

### Console Output

```
🔍 PaperBoom - arXiv Paper Search
==================================================
Query: vision transformer
Max results: 50
Min relevance: 0.3

📄 Found 50 papers
📊 Filtering by relevance...
   Original: 50 → Filtered: 32
   Average relevance: 0.65

📥 Importing 32 papers to Zotero...
   ✅ Imported: Vision Transformer for Small Objects
   ✅ Imported: A Survey of Vision Transformers
   ⏭️  Skipping duplicate: Deep Vision Transformer...

==================================================
📊 Summary:
   ✅ Imported: 28
   ⏭️  Skipped (duplicates): 3
   ❌ Failed: 1

📁 Categories:
   Computer Vision: 18
   Machine Learning: 10

📝 Report saved: reports/paperboom_report_20260406_143022.md
```

### Report Format

Generated reports include:
- Summary statistics
- Category distribution
- Full list of imported papers with titles, authors, arXiv links, categories, and tags

## Project Structure

```
paperboom/
├── config/
│   ├── categories.yaml    # Auto-categorization rules
│   ├── tags.yaml          # Auto-tagging rules
│   └── settings.yaml      # Global settings
├── src/
│   ├── __init__.py
│   ├── search.py          # arXiv API client
│   ├── filter.py          # Relevance filtering
│   ├── zotero_client.py   # Zotero API client
│   ├── organizer.py       # Auto-categorization & tagging
│   └── cli.py             # Click CLI
├── reports/               # Generated reports
├── .env                   # Environment variables (create from .env.example)
├── .env.example           # Environment template
├── main.py                # Entry point
├── requirements.txt       # Python dependencies
└── README.md
```

## Requirements

- Python 3.8+
- Zotero account with API access
- Internet connection

## Dependencies

- `feedparser` - arXiv Atom feed parsing
- `requests` - HTTP client
- `pyzotero` - Zotero API wrapper
- `click` - CLI framework
- `pyyaml` - YAML configuration
- `tqdm` - Progress bars
- `python-dotenv` - Environment management

## License

MIT
