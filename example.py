#!/usr/bin/env python3
"""
Simple example script showing how to use the manual miner components directly.
"""
from pathlib import Path
from src.crawlers.kohler import KohlerCrawler
from src.parsers.pdf_parser import PDFParser
from src.storage.database import DataStorage


def run_example():
    """Run a simple example crawl and parse operation."""
    print("🔧 Manual Miner Example")
    print("=" * 40)
    
    # Setup directories
    data_dir = Path("./example_data")
    data_dir.mkdir(exist_ok=True)
    
    # Initialize components
    print("📦 Initializing components...")
    crawler = KohlerCrawler(data_dir, max_requests_per_minute=60)
    parser = PDFParser()
    storage = DataStorage(data_dir / "example.db")
    
    try:
        # Crawl a single URL
        print("🕷️  Crawling Kohler support page...")
        result = crawler.crawl_url("https://www.kohler.com")
        
        print(f"✅ Found {len(result.documents_found)} documents")
        print(f"✅ Found {len(result.models_found)} models")
        
        # Save to database
        print("💾 Saving to database...")
        for doc in result.documents_found:
            storage.save_document(doc)
        
        for model in result.models_found:
            storage.save_model(model)
        
        # Parse any downloaded PDFs
        if result.documents_found:
            print("📄 Parsing documents...")
            processed_docs = parser.batch_parse(result.documents_found, data_dir / "processed")
            
            for proc_doc in processed_docs:
                storage.save_processed_document(proc_doc)
                print(f"  📋 {proc_doc.document_id}: {len(proc_doc.steps)} steps, {len(proc_doc.parts)} parts")
        
        # Show stats
        print("\\n📊 Final Statistics:")
        stats = storage.get_stats()
        print(f"  Documents: {stats.get('total_documents', 0)}")
        print(f"  Models: {stats.get('total_models', 0)}")
        print(f"  Processed: {stats.get('processed_documents', 0)}")
        
    except Exception as e:
        print(f"❌ Error: {e}")
    finally:
        storage.close()
    
    print("\\n🎉 Example completed!")


if __name__ == "__main__":
    run_example()