"""
Storage utilities for managing crawled and processed data.
"""
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from loguru import logger
from sqlalchemy import (
    Column, DateTime, Integer, String, Text, ForeignKey, 
    create_engine, Table
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship

from ..models.schemas import (
    Document, ProcessedDocument, ProductModel, CrawlSession, 
    InstructionStep, Part, ManufacturerType
)

Base = declarative_base()

# Association table for many-to-many relationship between documents and models
document_models = Table(
    'document_models',
    Base.metadata,
    Column('document_id', String, ForeignKey('documents.document_id')),
    Column('model_id', String, ForeignKey('models.model_id'))
)


class DocumentDB(Base):
    """Database model for documents."""
    __tablename__ = 'documents'
    
    document_id = Column(String, primary_key=True)
    url = Column(String, nullable=False)
    title = Column(String)
    document_type = Column(String, nullable=False)
    manufacturer = Column(String, nullable=False)
    file_path = Column(String)
    file_hash = Column(String)
    status = Column(String, nullable=False)
    fetched_at = Column(DateTime)
    
    # Relationships
    models = relationship("ProductModelDB", secondary=document_models, back_populates="documents")


class ProductModelDB(Base):
    """Database model for product models."""
    __tablename__ = 'models'
    
    model_id = Column(String, primary_key=True)
    brand = Column(String, nullable=False)
    model_number = Column(String, nullable=False)
    model_normalized = Column(String, nullable=False)
    product_name = Column(String)
    category = Column(String)
    source_url = Column(String)
    
    # Relationships
    documents = relationship("DocumentDB", secondary=document_models, back_populates="models")


class ProcessedDocumentDB(Base):
    """Database model for processed documents."""
    __tablename__ = 'processed_documents'
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    document_id = Column(String, ForeignKey('documents.document_id'), nullable=False)
    manufacturer = Column(String, nullable=False)
    document_type = Column(String, nullable=False)
    sections_json = Column(Text)  # JSON array of sections
    models_json = Column(Text)    # JSON array of model numbers
    processed_at = Column(DateTime, default=datetime.utcnow)


class InstructionStepDB(Base):
    """Database model for instruction steps."""
    __tablename__ = 'instruction_steps'
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    step_id = Column(String, nullable=False)
    document_id = Column(String, ForeignKey('documents.document_id'), nullable=False)
    step_number = Column(Integer, nullable=False)
    text = Column(Text, nullable=False)
    page = Column(Integer, nullable=False)
    warnings_json = Column(Text)  # JSON array of warnings
    tools_json = Column(Text)     # JSON array of tools
    parts_json = Column(Text)     # JSON array of part references


class PartDB(Base):
    """Database model for parts."""
    __tablename__ = 'parts'
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    part_id = Column(String, nullable=False)
    document_id = Column(String, ForeignKey('documents.document_id'), nullable=False)
    part_number = Column(String, nullable=False)
    name = Column(String, nullable=False)
    description = Column(String)
    quantity = Column(Integer, default=1)
    notes = Column(String)
    diagram_callout = Column(String)


class DataStorage:
    """Manages storage and retrieval of crawled and processed data."""
    
    def __init__(self, database_path: Path):
        self.database_path = database_path
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Create database engine
        self.engine = create_engine(f"sqlite:///{database_path}")
        Base.metadata.create_all(self.engine)
        
        # Create session factory
        Session = sessionmaker(bind=self.engine)
        self.session = Session()
        
        logger.info(f"Initialized database at {database_path}")
    
    def save_document(self, document: Document) -> bool:
        """Save a document to the database."""
        try:
            doc_db = DocumentDB(
                document_id=document.document_id,
                url=str(document.url),
                title=document.title,
                document_type=document.document_type.value,
                manufacturer=document.manufacturer.value,
                file_path=document.file_path,
                file_hash=document.file_hash,
                status=document.status.value,
                fetched_at=document.fetched_at
            )
            
            self.session.merge(doc_db)
            self.session.commit()
            return True
            
        except Exception as e:
            logger.error(f"Error saving document {document.document_id}: {e}")
            self.session.rollback()
            return False
    
    def save_model(self, model: ProductModel) -> bool:
        """Save a product model to the database."""
        try:
            model_db = ProductModelDB(
                model_id=model.model_id,
                brand=model.brand.value,
                model_number=model.model_number,
                model_normalized=model.model_normalized,
                product_name=model.product_name,
                category=model.category,
                source_url=str(model.source_url) if model.source_url else None
            )
            
            self.session.merge(model_db)
            self.session.commit()
            return True
            
        except Exception as e:
            logger.error(f"Error saving model {model.model_id}: {e}")
            self.session.rollback()
            return False
    
    def save_processed_document(self, processed_doc: ProcessedDocument) -> bool:
        """Save processed document data to the database."""
        try:
            # Save main processed document record
            proc_doc_db = ProcessedDocumentDB(
                document_id=processed_doc.document_id,
                manufacturer=processed_doc.manufacturer.value,
                document_type=processed_doc.document_type.value,
                sections_json=json.dumps(processed_doc.sections),
                models_json=json.dumps(processed_doc.models),
                processed_at=processed_doc.processed_at
            )
            
            self.session.merge(proc_doc_db)
            
            # Save instruction steps
            for step in processed_doc.steps:
                step_db = InstructionStepDB(
                    step_id=step.step_id,
                    document_id=processed_doc.document_id,
                    step_number=step.step_number,
                    text=step.text,
                    page=step.page,
                    warnings_json=json.dumps([w.dict() for w in step.warnings]),
                    tools_json=json.dumps(step.tools_required),
                    parts_json=json.dumps(step.parts_referenced)
                )
                self.session.merge(step_db)
            
            # Save parts
            for part in processed_doc.parts:
                part_db = PartDB(
                    part_id=part.part_id,
                    document_id=processed_doc.document_id,
                    part_number=part.part_number,
                    name=part.name,
                    description=part.description,
                    quantity=part.quantity,
                    notes=part.notes,
                    diagram_callout=part.diagram_callout
                )
                self.session.merge(part_db)
            
            self.session.commit()
            logger.info(f"Saved processed document {processed_doc.document_id}")
            return True
            
        except Exception as e:
            logger.error(f"Error saving processed document {processed_doc.document_id}: {e}")
            self.session.rollback()
            return False
    
    def get_documents_by_manufacturer(self, manufacturer: ManufacturerType) -> List[Document]:
        """Retrieve documents by manufacturer."""
        try:
            docs_db = self.session.query(DocumentDB).filter(
                DocumentDB.manufacturer == manufacturer.value
            ).all()
            
            documents = []
            for doc_db in docs_db:
                doc = Document(
                    document_id=doc_db.document_id,
                    url=doc_db.url,
                    title=doc_db.title,
                    document_type=doc_db.document_type,
                    manufacturer=manufacturer,
                    file_path=doc_db.file_path,
                    file_hash=doc_db.file_hash,
                    status=doc_db.status,
                    fetched_at=doc_db.fetched_at,
                    models=[]  # TODO: Load related models if needed
                )
                documents.append(doc)
            
            return documents
            
        except Exception as e:
            logger.error(f"Error retrieving documents for {manufacturer}: {e}")
            return []
    
    def get_models_for_document(self, document_id: str) -> List[ProductModel]:
        """Get models associated with a document."""
        try:
            doc_db = self.session.query(DocumentDB).filter(
                DocumentDB.document_id == document_id
            ).first()
            
            if not doc_db:
                return []
            
            models = []
            for model_db in doc_db.models:
                model = ProductModel(
                    model_id=model_db.model_id,
                    brand=ManufacturerType(model_db.brand),
                    model_number=model_db.model_number,
                    model_normalized=model_db.model_normalized,
                    product_name=model_db.product_name,
                    category=model_db.category,
                    source_url=model_db.source_url
                )
                models.append(model)
            
            return models
            
        except Exception as e:
            logger.error(f"Error retrieving models for document {document_id}: {e}")
            return []
    
    def search_by_model_number(self, model_number: str) -> List[Document]:
        """Search for documents by model number."""
        try:
            # Search in both document models and processed documents
            model_db = self.session.query(ProductModelDB).filter(
                ProductModelDB.model_number.like(f"%{model_number}%")
            ).first()
            
            if model_db:
                return [doc for doc in model_db.documents]
            
            return []
            
        except Exception as e:
            logger.error(f"Error searching for model {model_number}: {e}")
            return []
    
    def get_stats(self) -> dict:
        """Get database statistics."""
        try:
            stats = {
                "total_documents": self.session.query(DocumentDB).count(),
                "total_models": self.session.query(ProductModelDB).count(),
                "processed_documents": self.session.query(ProcessedDocumentDB).count(),
                "total_steps": self.session.query(InstructionStepDB).count(),
                "total_parts": self.session.query(PartDB).count(),
                "by_manufacturer": {}
            }
            
            # Count by manufacturer
            for mfg in ManufacturerType:
                count = self.session.query(DocumentDB).filter(
                    DocumentDB.manufacturer == mfg.value
                ).count()
                stats["by_manufacturer"][mfg.value] = count
            
            return stats
            
        except Exception as e:
            logger.error(f"Error getting stats: {e}")
            return {}
    
    def close(self):
        """Close database connection."""
        self.session.close()