"""
PDF parser for extracting structured data from manufacturer manuals.
"""
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import camelot
import fitz  # PyMuPDF
import pandas as pd
from loguru import logger
from pdfplumber import PDF

from ..models.schemas import (
    Document, InstructionStep, Part, ProcessedDocument, 
    Warning, DocumentType, ManufacturerType
)


class PDFParser:
    """
    Parses PDF documents to extract structured data.
    
    Handles:
    - Installation steps
    - Parts lists
    - Warnings and cautions
    - Diagrams and images
    """
    
    # Common step patterns
    STEP_PATTERNS = [
        r"^(STEP\s*)?(\d{1,2})([.)])\s*(.+)",
        r"^(\d{1,2})\.\s*(.+)",
        r"^(\d{1,2})\)\s*(.+)",
        r"^STEP\s*(\d{1,2})[:\-]?\s*(.+)",
    ]
    
    # Warning patterns
    WARNING_PATTERNS = [
        r"^(WARNING|CAUTION|NOTICE|DANGER|IMPORTANT)[:\-]?\s*(.+)",
        r"^⚠\s*(.+)",
        r"^!\s*(WARNING|CAUTION)[:\-]?\s*(.+)",
    ]
    
    # Parts table headers (flexible matching)
    PARTS_HEADERS = [
        "part number", "part #", "item", "qty", "quantity",
        "description", "name", "notes", "ref", "reference"
    ]
    
    def __init__(self):
        pass
    
    def _extract_text_with_layout(self, pdf_path: Path) -> List[Dict]:
        """Extract text with page layout information."""
        pages_data = []
        
        try:
            with fitz.open(str(pdf_path)) as doc:
                for page_num, page in enumerate(doc):
                    text = page.get_text("text")
                    
                    # Get text blocks with positioning
                    blocks = page.get_text("dict")
                    
                    page_data = {
                        "page": page_num + 1,
                        "text": text,
                        "lines": text.split("\\n") if text else [],
                        "blocks": blocks
                    }
                    pages_data.append(page_data)
                    
        except Exception as e:
            logger.error(f"Error extracting text from {pdf_path}: {e}")
            
        return pages_data
    
    def _parse_steps(self, pages_data: List[Dict]) -> List[InstructionStep]:
        """Extract numbered steps from the document."""
        steps = []
        current_step = None
        step_counter = 0
        
        for page_data in pages_data:
            page_num = page_data["page"]
            lines = page_data["lines"]
            
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                
                # Check if this line starts a new step
                step_match = None
                for pattern in self.STEP_PATTERNS:
                    match = re.match(pattern, line, re.IGNORECASE)
                    if match:
                        step_match = match
                        break
                
                if step_match:
                    # Save previous step if exists
                    if current_step:
                        steps.append(current_step)
                    
                    # Extract step number and text
                    if len(step_match.groups()) >= 4:  # STEP pattern
                        step_num = int(step_match.group(2))
                        step_text = step_match.group(4).strip()
                    else:  # Simple numbered pattern
                        step_num = int(step_match.group(1))
                        step_text = step_match.group(2).strip()
                    
                    step_counter += 1
                    step_id = f"step_{step_counter:03d}"
                    
                    current_step = InstructionStep(
                        step_id=step_id,
                        step_number=step_num,
                        text=step_text,
                        page=page_num,
                        warnings=[],
                        tools_required=[],
                        parts_referenced=[]
                    )
                    
                elif current_step:
                    # Check if this is a warning
                    warning_match = None
                    for pattern in self.WARNING_PATTERNS:
                        match = re.match(pattern, line, re.IGNORECASE)
                        if match:
                            warning_match = match
                            break
                    
                    if warning_match:
                        warning_type = warning_match.group(1).lower()
                        warning_text = warning_match.group(2) if len(warning_match.groups()) > 1 else line
                        
                        warning = Warning(
                            text=warning_text.strip(),
                            page=page_num,
                            warning_type=warning_type
                        )
                        current_step.warnings.append(warning)
                    else:
                        # Continue the step text
                        current_step.text += " " + line
        
        # Don't forget the last step
        if current_step:
            steps.append(current_step)
        
        return steps
    
    def _extract_tables(self, pdf_path: Path) -> List[pd.DataFrame]:
        """Extract tables from PDF using camelot."""
        tables = []
        
        try:
            # Try lattice method first (for tables with clear borders)
            lattice_tables = camelot.read_pdf(str(pdf_path), pages="all", flavor="lattice")
            tables.extend([t.df for t in lattice_tables])
            
            # If no tables found, try stream method (for tables without borders)
            if not tables:
                stream_tables = camelot.read_pdf(str(pdf_path), pages="all", flavor="stream")
                tables.extend([t.df for t in stream_tables])
                
        except Exception as e:
            logger.warning(f"Could not extract tables from {pdf_path}: {e}")
        
        return tables
    
    def _parse_parts_from_tables(self, tables: List[pd.DataFrame], document_id: str) -> List[Part]:
        """Parse parts information from extracted tables."""
        parts = []
        
        for table_idx, df in enumerate(tables):
            if df.empty:
                continue
            
            # Clean up the dataframe
            df = df.dropna(how="all").reset_index(drop=True)
            
            # Try to identify parts tables by looking for relevant headers
            header_row = 0
            for i, row in df.iterrows():
                row_text = " ".join(str(cell).lower() for cell in row if pd.notna(cell))
                if any(header in row_text for header in self.PARTS_HEADERS):
                    header_row = i
                    break
            
            # Skip if no parts headers found
            if header_row >= len(df) - 1:
                continue
            
            # Use the identified header row
            if header_row > 0:
                df = df.iloc[header_row:].reset_index(drop=True)
                df.columns = df.iloc[0]
                df = df.drop(0).reset_index(drop=True)
            
            # Map columns to our schema
            part_num_col = None
            name_col = None
            qty_col = None
            desc_col = None
            
            for col in df.columns:
                col_lower = str(col).lower()
                if any(term in col_lower for term in ["part", "item", "#"]):
                    part_num_col = col
                elif any(term in col_lower for term in ["name", "description", "desc"]):
                    if "name" in col_lower:
                        name_col = col
                    else:
                        desc_col = col
                elif any(term in col_lower for term in ["qty", "quantity", "quan"]):
                    qty_col = col
            
            # Extract parts
            for idx, row in df.iterrows():
                part_num = str(row.get(part_num_col, "")).strip() if part_num_col else ""
                name = str(row.get(name_col, "")).strip() if name_col else ""
                desc = str(row.get(desc_col, "")).strip() if desc_col else ""
                qty_str = str(row.get(qty_col, "1")).strip() if qty_col else "1"
                
                # Skip empty rows
                if not part_num and not name:
                    continue
                
                # Parse quantity
                qty = 1
                try:
                    qty_match = re.search(r"\\d+", qty_str)
                    if qty_match:
                        qty = int(qty_match.group())
                except:
                    pass
                
                part_id = f"{document_id}_part_{len(parts) + 1:03d}"
                
                part = Part(
                    part_id=part_id,
                    part_number=part_num or f"UNNAMED_{len(parts) + 1}",
                    name=name or desc or "Unnamed Part",
                    description=desc if desc != name else None,
                    quantity=qty,
                    notes=None
                )
                
                parts.append(part)
        
        return parts
    
    def _extract_images(self, pdf_path: Path, output_dir: Path) -> List[str]:
        """Extract images/diagrams from PDF."""
        output_dir.mkdir(parents=True, exist_ok=True)
        extracted_images = []
        
        try:
            with fitz.open(str(pdf_path)) as doc:
                for page_index in range(len(doc)):
                    page = doc[page_index]
                    image_list = page.get_images(full=True)
                    
                    for img_index, img in enumerate(image_list):
                        # Extract image
                        xref = img[0]
                        pix = fitz.Pixmap(doc, xref)
                        
                        # Convert CMYK to RGB if needed
                        if pix.n - pix.alpha >= 4:
                            pix = fitz.Pixmap(fitz.csRGB, pix)
                        
                        # Save image
                        image_name = f"page_{page_index + 1}_img_{img_index + 1}.png"
                        image_path = output_dir / image_name
                        pix.save(str(image_path))
                        
                        extracted_images.append(str(image_path))
                        
        except Exception as e:
            logger.error(f"Error extracting images from {pdf_path}: {e}")
        
        return extracted_images
    
    def parse_document(self, document: Document, output_dir: Path) -> Optional[ProcessedDocument]:
        """Parse a document and return structured data."""
        if not document.file_path:
            logger.error(f"No file path for document {document.document_id}")
            return None
        
        pdf_path = Path(document.file_path)
        if not pdf_path.exists():
            logger.error(f"File does not exist: {pdf_path}")
            return None
        
        logger.info(f"Parsing document: {pdf_path}")
        
        try:
            # Extract text with layout
            pages_data = self._extract_text_with_layout(pdf_path)
            if not pages_data:
                logger.error(f"Could not extract text from {pdf_path}")
                return None
            
            # Parse steps
            steps = self._parse_steps(pages_data)
            logger.info(f"Extracted {len(steps)} steps")
            
            # Extract tables and parse parts
            tables = self._extract_tables(pdf_path)
            parts = self._parse_parts_from_tables(tables, document.document_id)
            logger.info(f"Extracted {len(parts)} parts")
            
            # Extract images
            image_dir = output_dir / "images" / document.document_id
            diagrams = self._extract_images(pdf_path, image_dir)
            logger.info(f"Extracted {len(diagrams)} images")
            
            # Determine sections (basic heuristic)
            sections = []
            if steps:
                sections.append("Installation Instructions")
            if parts:
                sections.append("Parts List")
            if diagrams:
                sections.append("Diagrams")
            
            processed_doc = ProcessedDocument(
                document_id=document.document_id,
                manufacturer=document.manufacturer,
                models=document.models,
                document_type=document.document_type,
                sections=sections,
                steps=steps,
                parts=parts,
                diagrams=diagrams
            )
            
            return processed_doc
            
        except Exception as e:
            logger.error(f"Error parsing {pdf_path}: {e}")
            return None
    
    def batch_parse(self, documents: List[Document], output_dir: Path) -> List[ProcessedDocument]:
        """Parse multiple documents."""
        processed_docs = []
        
        for doc in documents:
            try:
                processed = self.parse_document(doc, output_dir)
                if processed:
                    processed_docs.append(processed)
            except Exception as e:
                logger.error(f"Error processing document {doc.document_id}: {e}")
        
        return processed_docs