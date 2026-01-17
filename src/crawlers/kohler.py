"""
Kohler-specific web crawler for extracting product manuals and parts documentation.
"""
import hashlib
import re
import time
from pathlib import Path
from typing import List, Optional, Set
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from loguru import logger
from ratelimit import limits, sleep_and_retry
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from ..models.schemas import (
    CrawlResult, CrawlStatus, Document, DocumentType, 
    ManufacturerType, ProductModel
)


class KohlerCrawler:
    """
    Crawler specifically designed for Kohler's website structure.
    
    Focuses on:
    - Installation guides
    - Service parts diagrams 
    - Product support pages
    """
    
    BASE_DOMAIN = "kohler.com"
    RESOURCES_DOMAIN = "resources.kohler.com"
    TECHCOMM_DOMAIN = "techcomm.kohler.com"
    
    # Entry points for crawling - focus on technical document sources
    ENTRY_POINTS = [
        "https://www.kohler.com/en/support/find-a-service-part",  # Service parts - likely to have PDFs
        "https://www.kohler.com/en/for-professionals/technical-specifications",  # Technical specs
        "https://resources.kohler.com",  # Resource site - may have PDFs
        "https://techcomm.kohler.com",  # Technical communications
        "https://www.kohler.com/en/inspiration/buying-guides",  # Buying guides may have PDFs
        "https://www.kohler.com/en/products/showers/shop-shower-trims-valves/anthem-duo-two-outlet-shower-digital-control-36364",  # Example product with embedded PDFs
    ]
    
    # Common Kohler model number patterns
    MODEL_PATTERNS = [
        r"\bK-\d{4,6}[-]?[A-Z]{0,4}\b",  # Standard K-##### format
        r"\b\d{4,6}[-][A-Z0-9]{1,4}\b",  # ####-XX format
    ]
    
    def __init__(self, data_dir: Path, max_requests_per_minute: int = 30):
        self.data_dir = Path(data_dir)
        self.raw_dir = self.data_dir / "raw"
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        
        # Setup session with retry strategy
        self.session = requests.Session()
        retry_strategy = Retry(
            total=3,
            status_forcelist=[429, 500, 502, 503, 504],
            backoff_factor=1
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)
        
        # Set browser-like headers to avoid blocking
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
            "DNT": "1",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
        })
        
        self.visited_urls: Set[str] = set()
        self.discovered_documents: List[Document] = []
        self.discovered_models: List[ProductModel] = []
    
    @sleep_and_retry
    @limits(calls=20, period=60)  # Reduced to 20 requests per minute to be more conservative
    def _make_request(self, url: str) -> Optional[requests.Response]:
        """Make a rate-limited HTTP request."""
        try:
            logger.info(f"Requesting: {url}")
            # Add a small delay to be more polite
            import time
            time.sleep(2)
            response = self.session.get(url, timeout=60)  # Increased timeout to 60 seconds
            response.raise_for_status()
            return response
        except requests.exceptions.Timeout as e:
            logger.warning(f"Timeout fetching {url}: {e}")
            return None
        except requests.exceptions.ConnectionError as e:
            logger.warning(f"Connection error fetching {url}: {e}")
            return None
        except requests.exceptions.HTTPError as e:
            logger.warning(f"HTTP error fetching {url}: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error fetching {url}: {e}")
            return None
    
    def _extract_model_numbers(self, text: str) -> List[str]:
        """Extract Kohler model numbers from text."""
        models = []
        for pattern in self.MODEL_PATTERNS:
            matches = re.findall(pattern, text, re.IGNORECASE)
            models.extend(matches)
        
        # Normalize and deduplicate
        normalized = []
        for model in models:
            # Convert to uppercase and standardize format
            clean_model = model.upper().replace(" ", "").strip()
            if clean_model not in normalized:
                normalized.append(clean_model)
        
        return normalized
    
    def _categorize_document(self, url: str, text: str = "") -> DocumentType:
        """Determine document type based on URL and content."""
        url_lower = url.lower()
        text_lower = text.lower()
        
        if any(term in url_lower for term in ["install", "installation"]):
            return DocumentType.INSTALLATION_GUIDE
        elif any(term in url_lower for term in ["parts", "service", "diagram"]):
            return DocumentType.SERVICE_PARTS
        elif any(term in url_lower for term in ["manual", "user", "guide"]):
            return DocumentType.USER_MANUAL
        elif any(term in url_lower for term in ["troubleshoot", "repair"]):
            return DocumentType.TROUBLESHOOTING
        elif any(term in url_lower for term in ["spec", "specification"]):
            return DocumentType.SPECIFICATION
        elif any(term in text_lower for term in ["installation", "install"]):
            return DocumentType.INSTALLATION_GUIDE
        else:
            return DocumentType.USER_MANUAL
    
    def _save_document(self, url: str, content: bytes, extension: str = ".pdf") -> str:
        """Save document content to local storage and return file path."""
        url_hash = hashlib.md5(url.encode()).hexdigest()
        filename = f"{url_hash}{extension}"
        file_path = self.raw_dir / filename
        
        with open(file_path, "wb") as f:
            f.write(content)
        
        logger.info(f"Saved document: {file_path}")
        return str(file_path)
    
    def _extract_links_from_page(self, url: str, soup: BeautifulSoup) -> List[Document]:
        """Extract relevant links from a Kohler page."""
        documents = []
        
        # Look for document links - expanded patterns
        document_selectors = [
            "a[href*='.pdf']",  # PDF links
            "a[href*='/pdf/']",  # PDF directory links
            "a[href*='manual']",  # Manual links
            "a[href*='installation']",  # Installation guide links
            "a[href*='guide']",  # Guide links
            "a[href*='instruction']",  # Instruction links
            "a[href*='specification']",  # Spec sheet links
            "a[href*='drawing']",  # Technical drawing links
            "a[href*='parts']",  # Parts list links
        ]
        
        # Also look for links in text content
        document_keywords = ['manual', 'installation', 'guide', 'instructions', 'specification', 
                           'drawing', 'parts', 'diagram', 'document', 'download']
        
        all_links = soup.select("a[href]")
        
        for link in all_links:
            href = link.get("href")
            if not href:
                continue
                
            full_url = urljoin(url, href)
            
            # Skip if we've already seen this URL
            if full_url in self.visited_urls:
                continue
            
            # Check if this looks like a technical document link (be more selective)
            is_document = False
            link_text = link.get_text(strip=True).lower()
            href_lower = href.lower()
            
            # Prioritize actual file downloads
            if any(ext in href_lower for ext in ['.pdf', '.doc', '.docx', '.zip']):
                is_document = True
            
            # Check for specific technical document patterns
            elif any(pattern in href_lower for pattern in ['manual', 'installation-guide', 'spec-sheet', 'instruction', 'parts-diagram', 'service-parts']):
                is_document = True
            
            # Check link text for specific document types
            elif any(keyword in link_text for keyword in ['installation manual', 'spec sheet', 'parts diagram', 'service manual', 'installation guide']):
                is_document = True
            
            # Skip general product pages unless they contain specific technical terms
            elif 'product' in href_lower:
                # Only include if it contains technical indicators
                if any(tech_term in href_lower for tech_term in ['install', 'spec', 'manual', 'parts', 'service']):
                    is_document = True
            
            if not is_document:
                continue
            
            # Extract title and context
            title = link.get_text(strip=True)
            if not title:
                title = link.get("title", "")
            if not title:
                title = href.split("/")[-1]  # Use filename as title
            
            # Determine document type
            doc_type = self._categorize_document(full_url, title)
            
            # Extract nearby model numbers
            parent_text = ""
            parent = link.parent
            if parent:
                parent_text = parent.get_text(" ", strip=True)
            
            models = self._extract_model_numbers(parent_text + " " + title)
            
            # Create document record
            doc_id = hashlib.md5(full_url.encode()).hexdigest()
            document = Document(
                document_id=doc_id,
                url=full_url,
                document_type=doc_type,
                title=title,
                manufacturer=ManufacturerType.KOHLER,
                models=models,
                status=CrawlStatus.PENDING
            )
            
            documents.append(document)
            self.visited_urls.add(full_url)
            logger.info(f"Found document: {title} ({doc_type}) - Models: {models}")
        
        return documents
    
    def _extract_pdf_urls_from_javascript(self, soup: BeautifulSoup) -> List[Document]:
        """Extract PDF URLs from JavaScript content in the page."""
        documents = []
        
        # Look for PDF URLs in script tags
        for script in soup.find_all('script'):
            script_content = script.string or ''
            if '.pdf' in script_content.lower():
                # Extract PDF URLs using regex - focus on Kohler's technical domains
                import re
                pdf_patterns = [
                    r'["\']([^"\']*(?:techcomm\.kohler\.com|scene7\.com)[^"\']*\.pdf)["\']',
                    r'["\']([^"\']*kohler[^"\']*\.pdf)["\']',
                    r'["\']([^"\']*\/pdf\/[^"\']*\.pdf)["\']',
                ]
                
                for pattern in pdf_patterns:
                    pdf_matches = re.findall(pattern, script_content, re.I)
                    for match in pdf_matches:
                        pdf_url = match.strip()
                        
                        # Ensure it's a complete URL
                        if not pdf_url.startswith('http'):
                            if pdf_url.startswith('//'):
                                pdf_url = f'https:{pdf_url}'
                            else:
                                continue  # Skip relative URLs for now
                        
                        # Create document record
                        doc_id = hashlib.md5(pdf_url.encode()).hexdigest()
                        title = pdf_url.split('/')[-1].replace('.pdf', '').replace('_', ' ').title()
                        
                        # Try to extract model number from filename
                        models = self._extract_model_numbers(pdf_url)
                        
                        document = Document(
                            document_id=doc_id,
                            url=pdf_url,
                            document_type=DocumentType.SPECIFICATION,  # Default to spec
                            title=f"PDF: {title}",
                            manufacturer=ManufacturerType.KOHLER,
                            models=models,
                            status=CrawlStatus.PENDING
                        )
                        
                        documents.append(document)
                        logger.info(f"Found PDF in JavaScript: {title} - {pdf_url}")
        
        return documents
    
    def _extract_product_models(self, soup: BeautifulSoup, source_url: str) -> List[ProductModel]:
        """Extract product model information from a page."""
        models = []
        
        # Look for model numbers in various page elements
        text_content = soup.get_text(" ", strip=True)
        found_models = self._extract_model_numbers(text_content)
        
        for model_num in found_models:
            # Try to find product name near the model number
            product_name = None
            
            # Look for model in headings
            for heading in soup.find_all(["h1", "h2", "h3"]):
                heading_text = heading.get_text(strip=True)
                if model_num in heading_text:
                    product_name = heading_text
                    break
            
            model_id = f"kohler_{model_num.lower().replace('-', '_')}"
            
            model = ProductModel(
                model_id=model_id,
                brand=ManufacturerType.KOHLER,
                model_number=model_num,
                model_normalized=model_num,
                product_name=product_name,
                source_url=source_url
            )
            
            models.append(model)
        
        return models
    
    def crawl_url(self, url: str) -> CrawlResult:
        """Crawl a single URL for documents and model information."""
        result = CrawlResult(
            url=url,
            manufacturer=ManufacturerType.KOHLER,
            status=CrawlStatus.IN_PROGRESS
        )
        
        try:
            response = self._make_request(url)
            if not response:
                result.status = CrawlStatus.FAILED
                result.error_message = "Failed to fetch URL"
                return result
            
            soup = BeautifulSoup(response.content, "html.parser")
            
            # Extract documents from HTML links
            documents = self._extract_links_from_page(url, soup)
            
            # Extract PDF URLs from JavaScript content
            js_documents = self._extract_pdf_urls_from_javascript(soup)
            documents.extend(js_documents)
            
            result.documents_found = documents
            self.discovered_documents.extend(documents)
            
            # Extract product models
            models = self._extract_product_models(soup, url)
            result.models_found = models
            self.discovered_models.extend(models)
            
            # Look for more pages to crawl (same domain only)
            if urlparse(url).netloc.endswith(self.BASE_DOMAIN):
                for link in soup.select("a[href]"):
                    href = link.get("href")
                    if href and ("support" in href.lower() or "parts" in href.lower()):
                        full_url = urljoin(url, href)
                        if urlparse(full_url).netloc.endswith(self.BASE_DOMAIN):
                            # Add to queue for later crawling
                            pass  # We'll implement queue management separately
            
            result.status = CrawlStatus.COMPLETED
            logger.info(f"Crawled {url}: {len(documents)} documents, {len(models)} models")
            
        except Exception as e:
            logger.error(f"Error crawling {url}: {e}")
            result.status = CrawlStatus.FAILED
            result.error_message = str(e)
        
        return result
    
    def download_document(self, document: Document) -> bool:
        """Download a document and save it locally."""
        try:
            logger.info(f"Downloading: {document.url}")
            response = self._make_request(str(document.url))
            if not response:
                return False
            
            # Determine file extension based on content type and URL
            url_path = urlparse(str(document.url)).path
            content_type = response.headers.get('content-type', '').lower()
            
            if '.pdf' in url_path.lower() or 'application/pdf' in content_type:
                extension = ".pdf"
            elif 'text/html' in content_type or response.content.startswith(b'<!DOCTYPE') or response.content.startswith(b'<html'):
                extension = ".html"
            elif '.doc' in url_path.lower():
                extension = ".doc"
            elif '.zip' in url_path.lower():
                extension = ".zip"
            else:
                # Default based on URL or content type
                extension = Path(url_path).suffix or ".html"
            
            # Only save if it's a real document, not just a regular webpage
            if extension == ".html" and not any(keyword in str(document.url).lower() for keyword in ['manual', 'guide', 'install', 'spec']):
                logger.info(f"Skipping webpage (not a document): {document.url}")
                return False
            
            # Save the file
            file_path = self._save_document(str(document.url), response.content, extension)
            
            # Update document record
            document.file_path = file_path
            document.file_hash = hashlib.md5(response.content).hexdigest()
            document.status = CrawlStatus.COMPLETED
            
            return True
            
        except Exception as e:
            logger.error(f"Error downloading {document.url}: {e}")
            document.status = CrawlStatus.FAILED
            return False
    
    def crawl(self, max_documents: int = 100) -> List[CrawlResult]:
        """
        Run a complete crawl session starting from entry points.
        """
        logger.info(f"Starting Kohler crawl (max {max_documents} documents)")
        
        results = []
        urls_to_crawl = list(self.ENTRY_POINTS)
        documents_downloaded = 0
        
        while urls_to_crawl and documents_downloaded < max_documents:
            url = urls_to_crawl.pop(0)
            
            if url in self.visited_urls:
                continue
            
            result = self.crawl_url(url)
            results.append(result)
            
            # Download discovered documents
            for document in result.documents_found:
                if documents_downloaded >= max_documents:
                    break
                
                if self.download_document(document):
                    documents_downloaded += 1
                    logger.info(f"Progress: {documents_downloaded}/{max_documents} documents downloaded")
                
                # Add small delay between downloads
                time.sleep(1)
        
        logger.info(f"Crawl completed: {documents_downloaded} documents downloaded")
        return results