# Manual Miner POC

A proof-of-concept application for extracting manufacturer knowledge from documentation, starting with Kohler and designed to expand to Kidde.

## 🎯 Overview

This project implements a pragmatic approach to extracting structured data from manufacturer manuals:
- **Phase A**: Crawl & collect documents (PDFs, manuals, parts diagrams)
- **Phase B**: Parse & structure content (steps, parts lists, warnings)
- **Phase C**: Index & query (model → parts → instructions)

The system focuses on respectful crawling with rate limiting, caching, and proper error handling.

## 🏗️ Project Structure

```
manual-miner-poc/
├── .devcontainer/           # Development container configuration
│   └── devcontainer.json
├── .github/
│   └── copilot-instructions.md
├── src/
│   ├── crawlers/           # Website crawlers
│   │   ├── __init__.py
│   │   └── kohler.py      # Kohler-specific crawler
│   ├── parsers/           # Document parsers
│   │   ├── __init__.py
│   │   └── pdf_parser.py  # PDF parsing with PyMuPDF
│   ├── models/            # Data models and schemas
│   │   ├── __init__.py
│   │   └── schemas.py     # Pydantic models
│   └── storage/           # Data storage utilities
│       ├── __init__.py
│       └── database.py    # SQLite database management
├── data/
│   ├── raw/              # Raw downloaded documents
│   └── processed/        # Structured output data
├── main.py              # CLI application
├── requirements.txt     # Python dependencies
└── README.md           # This file
```

## 🚀 Quick Start

### Using DevContainer (Recommended)

1. Open in VS Code with Dev Containers extension
2. VS Code will automatically build and open the container
3. Dependencies will be installed automatically

### Local Setup

```bash
# Clone and setup
git clone <repository>
cd manual-miner-poc

# Create virtual environment
python3.11 -m venv venv
source venv/bin/activate  # On Windows: venv\\Scripts\\activate

# Install dependencies
pip install -r requirements.txt
```

## 📖 Usage

The application provides a CLI interface for crawling and parsing:

### Basic Commands

```bash
# Run complete demo (crawl 10 Kohler docs + parse)
python main.py demo

# Crawl Kohler documentation (up to 100 documents)
python main.py crawl --manufacturer kohler --max-docs 100

# Parse downloaded documents
python main.py parse --manufacturer kohler

# View statistics
python main.py stats

# Search by model number
python main.py search "K-12345"
```

### Advanced Usage

```bash
# Crawl with custom data directory
python main.py --data-dir ./my-data crawl --manufacturer kohler

# Parse all manufacturers
python main.py parse

# Enable debug logging
python main.py --log-level DEBUG crawl --manufacturer kohler
```

## 🔧 How It Works

### 1. Crawling Process

The **KohlerCrawler** implements manufacturer-specific logic:

- **Entry Points**: Starts from support and product pages
- **Rate Limiting**: 30 requests/minute with exponential backoff
- **Model Detection**: Regex patterns for K-##### format model numbers
- **Document Types**: Installation guides, service parts, specifications
- **Respectful Crawling**: Proper headers, caching, error handling

### 2. Parsing Process

The **PDFParser** extracts structured data:

- **Text Extraction**: PyMuPDF for layout-aware text extraction
- **Step Detection**: Regex patterns for numbered installation steps
- **Parts Lists**: Table extraction using Camelot
- **Warnings**: Automatic detection of WARNING/CAUTION/NOTICE
- **Diagrams**: Image extraction for technical illustrations

### 3. Data Models

The system uses Pydantic models for type safety:

- `ProductModel`: Model numbers, brands, categories
- `Document`: URLs, types, download status
- `InstructionStep`: Numbered steps with warnings and tools
- `Part`: Part numbers, quantities, descriptions
- `ProcessedDocument`: Complete structured representation

## 📊 Output Structure

### Extracted Data

Each processed document contains:

```json
{
  "document_id": "abc123",
  "manufacturer": "kohler",
  "document_type": "installation_guide",
  "models": ["K-12345-CP"],
  "steps": [
    {
      "step_number": 1,
      "text": "Turn off water supply",
      "page": 3,
      "warnings": [
        {
          "text": "Hot water can cause burns",
          "warning_type": "warning"
        }
      ]
    }
  ],
  "parts": [
    {
      "part_number": "1234567",
      "name": "O-Ring Seal",
      "quantity": 2,
      "description": "Rubber seal for cartridge"
    }
  ]
}
```

### Database Schema

SQLite database with indexed tables:
- **documents**: URLs, metadata, download status
- **models**: Product model information
- **processed_documents**: Parsing results
- **instruction_steps**: Step-by-step procedures
- **parts**: Parts lists and specifications

## 🔍 Search & Query

The system supports:

- **Model Lookup**: Find all docs for a specific model
- **Parts Search**: Locate parts across all manuals
- **Content Search**: Full-text search in instructions
- **Manufacturer Filter**: Filter by brand (Kohler, Kidde)

## 🛠️ Configuration

### Rate Limiting

Crawling is limited to 30 requests per minute by default. Adjust in crawler initialization:

```python
crawler = KohlerCrawler(data_dir, max_requests_per_minute=60)
```

### Document Limits

Control crawl scope:

```bash
python main.py crawl --manufacturer kohler --max-docs 50
```

### Storage Location

Specify data directory:

```bash
python main.py --data-dir /path/to/data crawl --manufacturer kohler
```

## 📈 Monitoring & Logs

Logs are written to `data/logs/manual_miner.log` with rotation:
- **Crawl Progress**: URLs processed, documents found
- **Parse Results**: Steps and parts extracted
- **Error Details**: Failed downloads and parsing issues

## 🔮 Next Steps

### Immediate Improvements
- [ ] Add Kidde crawler implementation
- [ ] Implement OCR for scanned PDFs
- [ ] Add vision-based diagram parsing
- [ ] Create web interface for search

### Production Considerations
- [ ] Add Docker deployment
- [ ] Implement distributed crawling
- [ ] Add vector search for semantic queries
- [ ] Create API endpoints for integration

## 🤝 Contributing

1. Follow PEP 8 style guidelines
2. Add type hints for all functions
3. Update documentation for API changes

## 📄 License

This project is for educational and research purposes. Respect manufacturer terms of service and robots.txt files when crawling.

---

**Note**: This is a proof-of-concept. For production use, ensure compliance with website terms of service and implement additional error handling and monitoring.