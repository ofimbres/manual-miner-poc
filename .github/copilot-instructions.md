# Manual Miner POC Project

This is a manual miner proof of concept for extracting manufacturer knowledge from Kohler and Kidde documentation.

## Project Structure
- `src/crawlers/` - Web crawlers for different manufacturers
- `src/parsers/` - PDF and document parsers 
- `src/models/` - Data models and schemas
- `src/storage/` - Storage utilities and database interactions
- `data/raw/` - Raw crawled data (PDFs, HTML)
- `data/processed/` - Processed/structured data
- `tests/` - Unit and integration tests

## Development Guidelines
- Use Python 3.11+ with type hints
- Follow PEP 8 style guidelines
- Implement rate limiting and respectful crawling
- Cache all downloads to avoid re-fetching
- Include proper error handling and logging
- Focus on Kohler manufacturer initially, then expand to Kidde