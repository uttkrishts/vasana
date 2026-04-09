"""
PDF Text Extractor with PII Redaction using Docling.

This service extracts text from lab report PDFs using Docling with OCR support,
and redacts personal information for safe processing.
"""

import logging
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import EasyOcrOptions, PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption
    from docling.pipeline.standard_pdf_pipeline import StandardPdfPipeline
except ImportError:
    import traceback

    traceback.print_exc()
    DocumentConverter = None

logger = logging.getLogger(__name__)


@dataclass
class ExtractionResult:
    """Result of PDF extraction."""

    success: bool
    text: str
    original_text: str
    redacted_items: List[str]
    error: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


class PIIRedactor:
    """Redacts personally identifiable information from text."""

    # Common PII patterns for Indian medical reports
    PATTERNS = {
        "phone": {
            "pattern": r"\b(?:\+91[-.\s]?)?(?:\d{5}[-.\s]?\d{5}|\d{10})\b",
            "replacement": "[PHONE_REDACTED]",
        },
        "email": {
            "pattern": r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b",
            "replacement": "[EMAIL_REDACTED]",
        },
        "aadhar": {
            "pattern": r"\b\d{4}[-.\s]?\d{4}[-.\s]?\d{4}\b",
            "replacement": "[AADHAR_REDACTED]",
        },
        "pan": {
            "pattern": r"\b[A-Z]{5}\d{4}[A-Z]\b",
            "replacement": "[PAN_REDACTED]",
        },
        "address": {
            # Common address indicators
            "pattern": r"(?:Address|Addr|Residence|Home)[:\s]+[^\n]{20,}",
            "replacement": "[ADDRESS_REDACTED]",
        },
        "patient_id": {
            # Patient ID patterns like "Patient ID: 12345" or "PID: ABC123"
            "pattern": r"(?:Patient\s*(?:ID|No|Number)|PID|UHID)[:\s]*[A-Z0-9-]+",
            "replacement": "[PATIENT_ID_REDACTED]",
        },
        "date_of_birth": {
            "pattern": r"(?:DOB|Date\s*of\s*Birth|Birth\s*Date)[:\s]*\d{1,2}[-/]\d{1,2}[-/]\d{2,4}",
            "replacement": "[DOB_REDACTED]",
        },
    }

    # Names are harder to detect, using common salutations
    NAME_PATTERNS = [
        r"\b(?:Mr|Mrs|Ms|Dr|Miss)\.?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3}\b",
        r"\bName[:\s]+[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3}\b",
        r"\bPatient\s*Name[:\s]+[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3}\b",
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
            matches = re.finditer(config["pattern"], redacted_text, re.IGNORECASE)
            for match in matches:
                self.redacted_items.append(f"{pii_type}: {match.group()[:20]}...")
            redacted_text = re.sub(
                config["pattern"],
                config["replacement"],
                redacted_text,
                flags=re.IGNORECASE,
            )

        # Apply name patterns if aggressive mode
        if self.aggressive:
            for pattern in self.NAME_PATTERNS:
                matches = re.finditer(pattern, redacted_text)
                for match in matches:
                    self.redacted_items.append(f"name: {match.group()[:20]}...")
                redacted_text = re.sub(pattern, "[NAME_REDACTED]", redacted_text)

        return redacted_text


class PDFExtractor:
    """Extracts text from PDF files using Docling with OCR support and PII redaction."""

    def __init__(
        self,
        redact_pii: bool = True,
        aggressive_redaction: bool = False,
        ocr_languages: List[str] = None,
        force_ocr: bool = True,
    ):
        """
        Initialize PDF extractor with Docling.

        Args:
            redact_pii: Whether to redact PII
            aggressive_redaction: Use aggressive name detection
            ocr_languages: Languages for OCR (default: ["en"])
            force_ocr: Force OCR even if text layer exists
        """
        if DocumentConverter is None:
            raise ImportError(
                "docling is not installed. Install with: pip install docling"
            )

        self.redact_pii = redact_pii
        self.redactor = (
            PIIRedactor(aggressive=aggressive_redaction) if redact_pii else None
        )

        # Configure OCR options
        ocr_languages = ocr_languages or ["en"]
        ocr_options = EasyOcrOptions(lang=ocr_languages, force_full_page_ocr=force_ocr)

        # Configure PDF pipeline with OCR
        pipeline_options = PdfPipelineOptions(
            do_ocr=True,
            ocr_options=ocr_options,
        )

        # Initialize document converter
        self.converter = DocumentConverter(
            format_options={
                InputFormat.PDF: PdfFormatOption(
                    pipeline_cls=StandardPdfPipeline,
                    pipeline_options=pipeline_options,
                )
            }
        )

    def extract_from_bytes(
        self, pdf_bytes: bytes, filename: str = "document.pdf"
    ) -> ExtractionResult:
        """
        Extract text from PDF bytes using Docling.

        Args:
            pdf_bytes: PDF file content as bytes
            filename: Original filename (for logging)

        Returns:
            ExtractionResult with extracted and processed text
        """
        tmp_path = None
        try:
            logger.info(f"Extracting text from PDF using Docling: {filename}")

            # Write bytes to temporary file for Docling
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp_file:
                tmp_file.write(pdf_bytes)
                tmp_path = tmp_file.name

            # Convert PDF using Docling with OCR
            logger.info(f"Processing '{filename}' with Docling + EasyOCR...")
            result = self.converter.convert(tmp_path)

            # Export to markdown (Docling's native format)
            extracted_text = result.document.export_to_markdown()
            original_text = extracted_text

            if not original_text.strip():
                logger.warning(f"No text extracted from {filename}")
                return ExtractionResult(
                    success=False,
                    text="",
                    original_text="",
                    redacted_items=[],
                    error="No text content found in PDF",
                    metadata={"filename": filename},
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
                "filename": filename,
                "original_length": len(original_text),
                "redacted_length": len(redacted_text),
                "pages": getattr(result.document, "page_count", None),
            }

            logger.info(
                f"✅ Successfully extracted {len(original_text)} chars from {filename}"
            )

            return ExtractionResult(
                success=True,
                text=redacted_text,
                original_text=original_text,
                redacted_items=redacted_items,
                metadata=metadata,
            )

        except Exception as e:
            logger.error(f"Error extracting text from {filename}: {e}", exc_info=True)
            return ExtractionResult(
                success=False,
                text="",
                original_text="",
                redacted_items=[],
                error=str(e),
                metadata={"filename": filename},
            )
        finally:
            # Clean up temporary file
            if tmp_path:
                try:
                    Path(tmp_path).unlink()
                except Exception as e:
                    logger.warning(f"Failed to clean up temporary file: {e}")

    def extract_from_file(self, file_path: str) -> ExtractionResult:
        """
        Extract text from PDF file path.

        Args:
            file_path: Path to PDF file

        Returns:
            ExtractionResult with extracted and processed text
        """
        try:
            logger.info(f"Reading PDF file: {file_path}")
            with open(file_path, "rb") as f:
                pdf_bytes = f.read()

            return self.extract_from_bytes(pdf_bytes, filename=file_path)

        except Exception as e:
            logger.error(f"Error reading PDF file {file_path}: {e}")
            return ExtractionResult(
                success=False,
                text="",
                original_text="",
                redacted_items=[],
                error=str(e),
                metadata={"filename": file_path},
            )


# Convenience functions
def extract_lab_report(
    pdf_bytes: bytes, filename: str = "lab_report.pdf"
) -> ExtractionResult:
    """
    Extract and process a lab report PDF with OCR and PII redaction.

    Args:
        pdf_bytes: PDF content as bytes
        filename: Original filename

    Returns:
        ExtractionResult with redacted text
    """
    extractor = PDFExtractor(
        redact_pii=False,
        aggressive_redaction=True,
        force_ocr=True,
    )
    return extractor.extract_from_bytes(pdf_bytes, filename)


def extract_without_redaction(
    pdf_bytes: bytes, filename: str = "document.pdf"
) -> ExtractionResult:
    """
    Extract PDF text without PII redaction (for testing).

    Args:
        pdf_bytes: PDF content as bytes
        filename: Original filename

    Returns:
        ExtractionResult with original text
    """
    extractor = PDFExtractor(redact_pii=False, force_ocr=True)
    return extractor.extract_from_bytes(pdf_bytes, filename)


def extract_with_custom_ocr(
    pdf_bytes: bytes,
    filename: str = "document.pdf",
    languages: List[str] = None,
    force_ocr: bool = True,
    redact_pii: bool = True,
) -> ExtractionResult:
    """
    Extract PDF with custom OCR configuration.

    Args:
        pdf_bytes: PDF content as bytes
        filename: Original filename
        languages: OCR languages (e.g., ["en", "hi"] for English and Hindi)
        force_ocr: Force OCR even if text layer exists
        redact_pii: Whether to redact PII

    Returns:
        ExtractionResult with extracted and processed text
    """
    extractor = PDFExtractor(
        redact_pii=redact_pii,
        aggressive_redaction=redact_pii,
        ocr_languages=languages or ["en"],
        force_ocr=force_ocr,
    )
    return extractor.extract_from_bytes(pdf_bytes, filename)
