"""
PDF Text Extractor with PII Redaction and Markdown Conversion.

This service extracts text from lab report PDFs, redacts personal information,
and converts the content to markdown format for safe processing.
"""

import re
import logging
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field

try:
    from markitdown import MarkItDown
except ImportError:
    MarkItDown = None

logger = logging.getLogger(__name__)


@dataclass
class ExtractionResult:
    """Result of PDF extraction."""
    success: bool
    markdown_text: str
    original_text: str
    redacted_items: List[str]
    error: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


class PIIRedactor:
    """Redacts personally identifiable information from text."""
    
    # Common PII patterns for Indian medical reports
    PATTERNS = {
        'phone': {
            'pattern': r'\b(?:\+91[-.\s]?)?(?:\d{5}[-.\s]?\d{5}|\d{10})\b',
            'replacement': '[PHONE_REDACTED]'
        },
        'email': {
            'pattern': r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',
            'replacement': '[EMAIL_REDACTED]'
        },
        'aadhar': {
            'pattern': r'\b\d{4}[-.\s]?\d{4}[-.\s]?\d{4}\b',
            'replacement': '[AADHAR_REDACTED]'
        },
        'pan': {
            'pattern': r'\b[A-Z]{5}\d{4}[A-Z]\b',
            'replacement': '[PAN_REDACTED]'
        },
        'address': {
            # Common address indicators
            'pattern': r'(?:Address|Addr|Residence|Home)[:\s]+[^\n]{20,}',
            'replacement': '[ADDRESS_REDACTED]'
        },
        'patient_id': {
            # Patient ID patterns like "Patient ID: 12345" or "PID: ABC123"
            'pattern': r'(?:Patient\s*(?:ID|No|Number)|PID|UHID)[:\s]*[A-Z0-9-]+',
            'replacement': '[PATIENT_ID_REDACTED]'
        },
        'date_of_birth': {
            'pattern': r'(?:DOB|Date\s*of\s*Birth|Birth\s*Date)[:\s]*\d{1,2}[-/]\d{1,2}[-/]\d{2,4}',
            'replacement': '[DOB_REDACTED]'
        }
    }
    
    # Names are harder to detect, using common salutations
    NAME_PATTERNS = [
        r'\b(?:Mr|Mrs|Ms|Dr|Miss)\.?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3}\b',
        r'\bName[:\s]+[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3}\b',
        r'\bPatient\s*Name[:\s]+[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3}\b'
    ]
    
    def __init__(self, aggressive: bool = False):
        """
        Initialize PII redactor.
        
        Args:
            aggressive: If True, applies more aggressive name detection
        """
        self.aggressive = aggressive
        self.redacted_items = []
    
    def redact(self, text: str) -> str:
        """
        Redact PII from text.
        
        Args:
            text: Original text
            
        Returns:
            Text with PII redacted
        """
        if not text:
            return text
        
        self.redacted_items = []
        redacted_text = text
        
        # Apply standard PII patterns
        for pii_type, config in self.PATTERNS.items():
            matches = re.finditer(config['pattern'], redacted_text, re.IGNORECASE)
            for match in matches:
                self.redacted_items.append(f"{pii_type}: {match.group()[:20]}...")
            redacted_text = re.sub(config['pattern'], config['replacement'], 
                                  redacted_text, flags=re.IGNORECASE)
        
        # Apply name patterns if aggressive mode
        if self.aggressive:
            for pattern in self.NAME_PATTERNS:
                matches = re.finditer(pattern, redacted_text)
                for match in matches:
                    self.redacted_items.append(f"name: {match.group()[:20]}...")
                redacted_text = re.sub(pattern, '[NAME_REDACTED]', redacted_text)
        
        return redacted_text


# Microsoft's markitdown handles conversion automatically


class PDFExtractor:
    """Extracts text from PDF files with PII redaction."""
    
    def __init__(self, redact_pii: bool = True, aggressive_redaction: bool = False):
        """
        Initialize PDF extractor.
        
        Args:
            redact_pii: Whether to redact PII
            aggressive_redaction: Use aggressive name detection
        """
        if MarkItDown is None:
            raise ImportError("markitdown is not installed. Install with: pip install markitdown")
        
        self.redact_pii = redact_pii
        self.redactor = PIIRedactor(aggressive=aggressive_redaction) if redact_pii else None
        self.converter = MarkItDown()
    
    def extract_from_bytes(self, pdf_bytes: bytes, filename: str = "document.pdf") -> ExtractionResult:
        """
        Extract text from PDF bytes.
        
        Args:
            pdf_bytes: PDF file content as bytes
            filename: Original filename (for logging)
            
        Returns:
            ExtractionResult with extracted and processed text
        """
        try:
            logger.info(f"Extracting text from PDF: {filename}")
            
            # Write bytes to temporary file for markitdown
            import tempfile
            with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as tmp_file:
                tmp_file.write(pdf_bytes)
                tmp_path = tmp_file.name
            
            try:
                # Convert PDF to markdown using markitdown
                result = self.converter.convert(tmp_path)
                markdown_text = result.text_content
                
                # Store original markdown before redaction
                original_text = markdown_text
                
                if not original_text.strip():
                    logger.warning(f"No text extracted from {filename}")
                    return ExtractionResult(
                        success=False,
                        markdown_text="",
                        original_text="",
                        redacted_items=[],
                        error="No text content found in PDF",
                        metadata={'filename': filename}
                    )
                
                # Redact PII if enabled
                redacted_text = original_text
                redacted_items = []
                
                if self.redact_pii:
                    redacted_text = self.redactor.redact(original_text)
                    redacted_items = self.redactor.redacted_items
                    logger.info(f"Redacted {len(redacted_items)} PII items from {filename}")
                
                # Extract metadata
                metadata = {
                    'filename': filename,
                    'original_length': len(original_text),
                    'redacted_length': len(redacted_text)
                }
                
                logger.info(f"✅ Successfully extracted {len(original_text)} chars from {filename}")
                
                return ExtractionResult(
                    success=True,
                    markdown_text=redacted_text,
                    original_text=original_text,
                    redacted_items=redacted_items,
                    metadata=metadata
                )
            finally:
                # Clean up temporary file
                import os
                try:
                    os.unlink(tmp_path)
                except Exception:
                    pass  # Ignore cleanup errors
        
        except Exception as e:
            logger.error(f"Error extracting text from {filename}: {e}")
            return ExtractionResult(
                success=False,
                markdown_text="",
                original_text="",
                redacted_items=[],
                error=str(e)
            )
    
    def extract_from_file(self, file_path: str) -> ExtractionResult:
        """
        Extract text from PDF file path.
        
        Args:
            file_path: Path to PDF file
            
        Returns:
            ExtractionResult with extracted and processed text
        """
        try:
            with open(file_path, 'rb') as f:
                pdf_bytes = f.read()
            
            return self.extract_from_bytes(pdf_bytes, filename=file_path)
        
        except Exception as e:
            logger.error(f"Error reading PDF file {file_path}: {e}")
            return ExtractionResult(
                success=False,
                markdown_text="",
                original_text="",
                redacted_items=[],
                error=str(e)
            )


# Convenience functions
def extract_lab_report(pdf_bytes: bytes, filename: str = "lab_report.pdf") -> ExtractionResult:
    """
    Extract and process a lab report PDF.
    
    Args:
        pdf_bytes: PDF content as bytes
        filename: Original filename
        
    Returns:
        ExtractionResult with redacted markdown text
    """
    extractor = PDFExtractor(redact_pii=True, aggressive_redaction=True)
    return extractor.extract_from_bytes(pdf_bytes, filename)


def extract_without_redaction(pdf_bytes: bytes, filename: str = "document.pdf") -> ExtractionResult:
    """
    Extract PDF text without PII redaction (for testing).
    
    Args:
        pdf_bytes: PDF content as bytes
        filename: Original filename
        
    Returns:
        ExtractionResult with original text
    """
    extractor = PDFExtractor(redact_pii=False)
    return extractor.extract_from_bytes(pdf_bytes, filename)
