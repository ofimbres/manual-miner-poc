"""
Data models for the manual miner POC.
"""
from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, HttpUrl, Field


class ManufacturerType(str, Enum):
    """Supported manufacturer types."""
    KOHLER = "kohler"
    KIDDE = "kidde"


class DocumentType(str, Enum):
    """Types of documents we can process."""
    INSTALLATION_GUIDE = "installation_guide"
    SERVICE_PARTS = "service_parts"
    USER_MANUAL = "user_manual"
    TROUBLESHOOTING = "troubleshooting"
    SPECIFICATION = "specification"


class CrawlStatus(str, Enum):
    """Status of crawl operations."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class ProductModel(BaseModel):
    """Represents a product model."""
    model_id: str = Field(..., description="Unique model identifier")
    brand: ManufacturerType
    model_number: str = Field(..., description="Manufacturer model number")
    model_normalized: str = Field(..., description="Normalized model number")
    product_name: Optional[str] = None
    category: Optional[str] = None
    source_url: Optional[HttpUrl] = None


class Document(BaseModel):
    """Represents a discovered document."""
    document_id: str = Field(..., description="Unique document identifier")
    url: HttpUrl
    document_type: DocumentType
    title: Optional[str] = None
    file_path: Optional[str] = None
    file_hash: Optional[str] = None
    manufacturer: ManufacturerType
    models: List[str] = Field(default_factory=list, description="Associated model IDs")
    fetched_at: Optional[datetime] = None
    status: CrawlStatus = CrawlStatus.PENDING


class Warning(BaseModel):
    """Represents a warning or caution in instructions."""
    text: str
    page: int
    warning_type: str = Field(default="warning", description="warning, caution, notice")


class InstructionStep(BaseModel):
    """Represents a single instruction step."""
    step_id: str = Field(..., description="Unique step identifier")
    step_number: int
    text: str
    page: int
    warnings: List[Warning] = Field(default_factory=list)
    tools_required: List[str] = Field(default_factory=list)
    parts_referenced: List[str] = Field(default_factory=list)


class Part(BaseModel):
    """Represents a part from a parts list or diagram."""
    part_id: str = Field(..., description="Unique part identifier")
    part_number: str
    name: str
    description: Optional[str] = None
    quantity: Optional[int] = 1
    notes: Optional[str] = None
    diagram_callout: Optional[str] = None


class ProcessedDocument(BaseModel):
    """Represents a fully processed document with extracted data."""
    document_id: str = Field(..., description="References Document.document_id")
    manufacturer: ManufacturerType
    models: List[str] = Field(default_factory=list, description="Associated model numbers")
    document_type: DocumentType
    sections: List[str] = Field(default_factory=list, description="Document sections found")
    steps: List[InstructionStep] = Field(default_factory=list)
    parts: List[Part] = Field(default_factory=list)
    diagrams: List[str] = Field(default_factory=list, description="Extracted diagram file paths")
    processed_at: datetime = Field(default_factory=datetime.utcnow)


class CrawlResult(BaseModel):
    """Results from a crawl operation."""
    url: HttpUrl
    manufacturer: ManufacturerType
    status: CrawlStatus
    documents_found: List[Document] = Field(default_factory=list)
    models_found: List[ProductModel] = Field(default_factory=list)
    error_message: Optional[str] = None
    crawled_at: datetime = Field(default_factory=datetime.utcnow)


class CrawlSession(BaseModel):
    """Represents a complete crawl session."""
    session_id: str = Field(..., description="Unique session identifier")
    manufacturer: ManufacturerType
    start_urls: List[HttpUrl]
    max_documents: int = 100
    started_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
    status: CrawlStatus = CrawlStatus.PENDING
    results: List[CrawlResult] = Field(default_factory=list)
    total_documents: int = 0
    total_pdfs: int = 0