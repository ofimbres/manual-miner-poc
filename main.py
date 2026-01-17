#!/usr/bin/env python3
"""
Manual Miner POC - Main application for crawling and parsing manufacturer documentation.
"""
import uuid
from datetime import datetime
from pathlib import Path

import click
from loguru import logger

from src.crawlers.kohler import KohlerCrawler
from src.parsers.pdf_parser import PDFParser
from src.storage.database import DataStorage
from src.models.schemas import ManufacturerType, CrawlSession, CrawlStatus


@click.group()
@click.option('--data-dir', default='./data', help='Data directory path')
@click.option('--log-level', default='INFO', help='Logging level')
@click.pass_context
def cli(ctx, data_dir, log_level):
    """Manual Miner POC - Extract manufacturer knowledge from documentation."""
    ctx.ensure_object(dict)
    ctx.obj['data_dir'] = Path(data_dir)
    ctx.obj['data_dir'].mkdir(parents=True, exist_ok=True)
    
    # Setup logging
    logger.remove()
    logger.add(
        ctx.obj['data_dir'] / 'logs' / 'manual_miner.log',
        rotation='10 MB',
        retention='30 days',
        level=log_level
    )
    logger.add(lambda msg: click.echo(msg, err=True), level=log_level)


@cli.command()
@click.option('--manufacturer', type=click.Choice(['kohler', 'kidde']), required=True,
              help='Manufacturer to crawl')
@click.option('--max-docs', default=100, help='Maximum documents to crawl')
@click.pass_context
def crawl(ctx, manufacturer, max_docs):
    """Crawl manufacturer websites for documentation."""
    data_dir = ctx.obj['data_dir']
    
    logger.info(f"Starting crawl for {manufacturer} (max {max_docs} documents)")
    
    # Initialize storage
    db_path = data_dir / 'manual_miner.db'
    storage = DataStorage(db_path)
    
    try:
        if manufacturer == 'kohler':
            crawler = KohlerCrawler(data_dir, max_requests_per_minute=30)
            manufacturer_enum = ManufacturerType.KOHLER
        else:
            logger.error(f"Crawler for {manufacturer} not implemented yet")
            return
        
        # Create crawl session
        session_id = str(uuid.uuid4())
        session = CrawlSession(
            session_id=session_id,
            manufacturer=manufacturer_enum,
            start_urls=crawler.ENTRY_POINTS,
            max_documents=max_docs,
            status=CrawlStatus.IN_PROGRESS
        )
        
        # Run crawl
        results = crawler.crawl(max_documents=max_docs)
        
        # Save results to database
        documents_saved = 0
        models_saved = 0
        
        for result in results:
            # Save documents
            for doc in result.documents_found:
                if storage.save_document(doc):
                    documents_saved += 1
            
            # Save models
            for model in result.models_found:
                if storage.save_model(model):
                    models_saved += 1
        
        # Update session
        session.status = CrawlStatus.COMPLETED
        session.completed_at = datetime.utcnow()
        session.total_documents = documents_saved
        session.results = results
        
        logger.info(f"Crawl completed: {documents_saved} documents, {models_saved} models saved")
        
        # Print summary
        click.echo(f"\\n📊 Crawl Summary for {manufacturer.title()}")
        click.echo(f"Documents discovered: {documents_saved}")
        click.echo(f"Models discovered: {models_saved}")
        click.echo(f"Session ID: {session_id}")
        
    except Exception as e:
        logger.error(f"Crawl failed: {e}")
        raise
    finally:
        storage.close()


@cli.command()
@click.option('--manufacturer', type=click.Choice(['kohler', 'kidde']), 
              help='Filter by manufacturer')
@click.pass_context
def parse(ctx, manufacturer):
    """Parse downloaded documents to extract structured data."""
    data_dir = ctx.obj['data_dir']
    
    logger.info("Starting document parsing")
    
    # Initialize storage and parser
    db_path = data_dir / 'manual_miner.db'
    storage = DataStorage(db_path)
    parser = PDFParser()
    
    try:
        # Get documents to parse
        if manufacturer:
            mfg_enum = ManufacturerType(manufacturer)
            documents = storage.get_documents_by_manufacturer(mfg_enum)
        else:
            # Get all documents (implement if needed)
            documents = storage.get_documents_by_manufacturer(ManufacturerType.KOHLER)
            documents.extend(storage.get_documents_by_manufacturer(ManufacturerType.KIDDE))
        
        if not documents:
            click.echo("No documents found to parse")
            return
        
        click.echo(f"Found {len(documents)} documents to parse")
        
        # Parse documents
        processed_dir = data_dir / 'processed'
        processed_docs = parser.batch_parse(documents, processed_dir)
        
        # Save processed data
        saved_count = 0
        for proc_doc in processed_docs:
            if storage.save_processed_document(proc_doc):
                saved_count += 1
        
        logger.info(f"Parsing completed: {saved_count}/{len(documents)} documents processed")
        
        # Print summary
        click.echo(f"\\n📋 Parsing Summary")
        click.echo(f"Documents processed: {saved_count}/{len(documents)}")
        
        for proc_doc in processed_docs:
            click.echo(f"\\n📄 {proc_doc.document_id}")
            click.echo(f"  Type: {proc_doc.document_type}")
            click.echo(f"  Steps: {len(proc_doc.steps)}")
            click.echo(f"  Parts: {len(proc_doc.parts)}")
            click.echo(f"  Diagrams: {len(proc_doc.diagrams)}")
        
    except Exception as e:
        logger.error(f"Parsing failed: {e}")
        raise
    finally:
        storage.close()


@cli.command()
@click.pass_context
def stats(ctx):
    """Show database statistics."""
    data_dir = ctx.obj['data_dir']
    db_path = data_dir / 'manual_miner.db'
    
    if not db_path.exists():
        click.echo("No database found. Run crawl command first.")
        return
    
    storage = DataStorage(db_path)
    
    try:
        stats_data = storage.get_stats()
        
        click.echo("\\n📊 Manual Miner Statistics")
        click.echo("=" * 40)
        click.echo(f"Total Documents: {stats_data.get('total_documents', 0)}")
        click.echo(f"Product Models: {stats_data.get('total_models', 0)}")
        click.echo(f"Processed Documents: {stats_data.get('processed_documents', 0)}")
        click.echo(f"Instruction Steps: {stats_data.get('total_steps', 0)}")
        click.echo(f"Parts Extracted: {stats_data.get('total_parts', 0)}")
        
        click.echo("\\n📈 By Manufacturer:")
        for mfg, count in stats_data.get('by_manufacturer', {}).items():
            click.echo(f"  {mfg.title()}: {count} documents")
            
    except Exception as e:
        logger.error(f"Error getting stats: {e}")
        raise
    finally:
        storage.close()


@cli.command()
@click.argument('model_number')
@click.pass_context
def search(ctx, model_number):
    """Search for documents by model number."""
    data_dir = ctx.obj['data_dir']
    db_path = data_dir / 'manual_miner.db'
    
    if not db_path.exists():
        click.echo("No database found. Run crawl command first.")
        return
    
    storage = DataStorage(db_path)
    
    try:
        documents = storage.search_by_model_number(model_number)
        
        if not documents:
            click.echo(f"No documents found for model: {model_number}")
            return
        
        click.echo(f"\\n🔍 Found {len(documents)} documents for model: {model_number}")
        click.echo("=" * 50)
        
        for doc in documents:
            click.echo(f"\\n📄 {doc.title or 'Untitled'}")
            click.echo(f"  ID: {doc.document_id}")
            click.echo(f"  Type: {doc.document_type}")
            click.echo(f"  URL: {doc.url}")
            click.echo(f"  File: {doc.file_path}")
            
    except Exception as e:
        logger.error(f"Error searching: {e}")
        raise
    finally:
        storage.close()


@cli.command()
@click.pass_context
def demo(ctx):
    """Run a complete demo: crawl Kohler docs and parse them."""
    data_dir = ctx.obj['data_dir']
    
    click.echo("🚀 Starting Manual Miner Demo")
    click.echo("This will crawl Kohler documentation and parse the results")
    click.echo("")
    
    # Step 1: Crawl
    click.echo("Step 1: Crawling Kohler documentation...")
    ctx.invoke(crawl, manufacturer='kohler', max_docs=10)
    
    # Step 2: Parse
    click.echo("\\nStep 2: Parsing downloaded documents...")
    ctx.invoke(parse, manufacturer='kohler')
    
    # Step 3: Show stats
    click.echo("\\nStep 3: Final statistics...")
    ctx.invoke(stats)
    
    click.echo("\\n✅ Demo completed!")


if __name__ == '__main__':
    cli()