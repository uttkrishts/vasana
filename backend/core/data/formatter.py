"""
Data formatting utilities to prepare ingested data for agent processing.
Converts raw database data into structured assessment items.
"""

import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List

from backend.core.agents.summary_store import SummaryStore, get_summary_store
from backend.core.agents.workers import extract_single_lab_doc, is_pdf
from backend.core.data.cpet_matrix import build_cpet_matrix

logger = logging.getLogger(__name__)


def serialize_value(obj):
    """Convert non-serializable objects to serializable format."""
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    elif isinstance(obj, Decimal):
        return float(obj)
    elif isinstance(obj, bytes):
        return obj.decode("utf-8", errors="ignore")
    elif hasattr(obj, "__dict__"):
        return str(obj)
    return obj


def make_serializable(data):
    """Recursively make data JSON serializable."""
    if isinstance(data, dict):
        return {k: make_serializable(v) for k, v in data.items()}
    elif isinstance(data, list):
        return [make_serializable(item) for item in data]
    else:
        return serialize_value(data)


def normalize_hpa_name(assessment_id: int) -> str:
    """
    Map HPA assessment IDs to human-readable names.
    Safe default ensures future assessments won't break analysis.
    """
    mapping = {
        3: "stress presence",
        4: "sleep quality",
        5: "happiness levels",
        6: "quality of life",
        7: "alcohol consumption",
        8: "social support",
        9: "anxiety severity",
    }

    return mapping.get(assessment_id, f"HPA Assessment {assessment_id}")


class AssessmentDataFormatter:
    """Formatter for converting raw ticket data into assessment items."""

    @staticmethod
    def format_vitals(vitals_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Format vitals data into a structured assessment item.

        Args:
            vitals_data: Raw vitals data from database

        Returns:
            Formatted assessment item
        """
        if not vitals_data:
            return None

        # Check if there's ANY meaningful data (at least one non-None, non-empty value in the dict)
        has_content = any(
            value is not None and value != "" and value != {}
            for value in vitals_data.values()
        )

        if not has_content:
            return None

        return {
            "assessment_type": "physical",
            "assessment_name": "vitals",
            "payload": make_serializable(vitals_data),
        }

    @staticmethod
    def format_xray(xray_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Format X-ray data into a structured assessment item.

        Args:
            xray_data: Raw X-ray data from database

        Returns:
            Formatted assessment item
        """
        if not xray_data:
            return None

        # Check if there's any meaningful content
        has_content = any(
            [
                xray_data.get("history", "").strip(),
                xray_data.get("finding", "").strip(),
                xray_data.get("impression", "").strip(),
            ]
        )

        if not has_content:
            return None

        # Format for radiologist expert
        formatted_payload = {
            "history": xray_data.get("history", ""),
            "comparison": xray_data.get("comparison", ""),
            "finding": xray_data.get("finding", ""),
            "impression": xray_data.get("impression", ""),
            "datetime": serialize_value(xray_data.get("datetime", "")),
        }

        return {
            "assessment_type": "physical",
            "assessment_name": "chest_xray",
            "payload": make_serializable(formatted_payload),
        }

    @staticmethod
    def format_ultrasound(ultrasound_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Format ultrasound data with descriptions into a structured assessment item.

        Args:
            ultrasound_data: Raw ultrasound data with descriptions

        Returns:
            Formatted assessment item
        """
        if not ultrasound_data:
            return None

        ultrasound_main = ultrasound_data.get("ultrasound", {})
        descriptions = ultrasound_data.get("descriptions", [])

        # Check if there's any meaningful content
        has_content = any(
            [
                ultrasound_main.get("history", "").strip(),
                ultrasound_main.get("impression", "").strip(),
                len(descriptions) > 0,
            ]
        )

        if not has_content:
            return None

        # Combine ultrasound main data with descriptions
        payload = {
            "history": ultrasound_main.get("history", ""),
            "comparison": ultrasound_main.get("comparison", ""),
            "impression": ultrasound_main.get("impression", ""),
            "descriptions": make_serializable(descriptions),
        }

        return {
            "assessment_type": "physical",
            "assessment_name": "ultrasound",
            "payload": make_serializable(payload),
        }

    @staticmethod
    def format_cpet_summary(
        cpet_summary_data: Dict[str, Any], ticket_number: int
    ) -> Dict[str, Any]:
        """
        Format CPET summary data with matrix into a structured assessment item.

        Args:
            cpet_summary_data: Raw CPET summary data (INTERPRETATION, AEROBIC FITNESS, EKG SUMMARY)
            ticket_number: Ticket number for fetching CPET matrix

        Returns:
            Formatted assessment item
        """
        if not cpet_summary_data:
            return None

        # Check if there's meaningful CPET data (at least one of the key fields)
        required_fields = ["INTERPRETATION", "AEROBIC FITNESS", "EKG SUMMARY"]
        has_content = any(
            cpet_summary_data.get(field)
            and cpet_summary_data.get(field, {}).get("value")
            for field in required_fields
        )

        if not has_content:
            return None

        # Build CPET matrix
        try:
            cpet_matrix = build_cpet_matrix(ticket_number, format="json")
        except Exception as e:
            logger.warning(
                f"Could not build CPET matrix for ticket {ticket_number}: {e}"
            )
            cpet_matrix = []

        # Combine summary labels with matrix
        payload = {
            "summary": make_serializable(cpet_summary_data),
            "matrix": make_serializable(cpet_matrix),
        }

        return {
            "assessment_type": "physical",
            "assessment_name": "cpet",
            "payload": make_serializable(payload),
        }

    @staticmethod
    def format_peplan(peplan_data: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Format PE plan description data into a structured assessment item.

        Args:
            peplan_data: Raw PE plan description data from database

        Returns:
            Formatted assessment item
        """
        if not peplan_data or len(peplan_data) == 0:
            return None

        # Check if list has meaningful content (not just empty dicts)
        has_content = any(
            any(v for v in item.values() if v)
            for item in peplan_data
            if isinstance(item, dict)
        )

        if not has_content:
            return None

        return {
            "assessment_type": "physical",
            "assessment_name": "physical_examination_plan",
            "payload": make_serializable(peplan_data),
        }

    @staticmethod
    def format_documents(documents_data: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Takes documents (with PDF content_refs), extracts text in parallel,
        and returns a payload with text-based content_refs.
        """
        if not documents_data:
            return None

        # Filter for valid documents that have a content_ref to the PDF
        valid_documents = [
            doc
            for doc in documents_data
            if doc
            and doc.get("content_ref")
            and doc.get("file_name")
            and is_pdf(doc.get("file_name"))
        ]

        if not valid_documents:
            logger.debug(
                f"Rejected {len(documents_data)} documents - missing file_name or content_ref"
            )
            return None

        store = get_summary_store()
        extracted_docs = []

        with ThreadPoolExecutor(max_workers=3) as executor:
            futures = [
                executor.submit(extract_single_lab_doc, doc) for doc in valid_documents
            ]

            for future in as_completed(futures):
                res = future.result()
                if res:
                    extracted_docs.append(res)

        if not extracted_docs:
            return None

        # 🔥 Combine all extracted text
        combined_texts = []

        for doc in extracted_docs:
            text = store.resolve(doc["content_ref"])
            if text:
                combined_texts.append(f"--- {doc['file_name']} ---\n{text}")

        final_text = "\n\n".join(combined_texts)

        # 🔥 Store ONE reference
        final_ref = store.store(final_text, prefix="lab_combined")

        return {
            "assessment_type": "lab",  # ✅ FIXED (not "labs")
            "assessment_name": "Lab Reports",
            "payload": final_ref,  # ✅ SINGLE REF
        }

    @staticmethod
    def format_hpa_results(hpa_results: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Format HPA (Health Psychological Assessment) results into a structured assessment item.
        """
        if not hpa_results or len(hpa_results) == 0:
            return None

        formatted_items = []

        for row in hpa_results:
            assessment_id = row.get("assessment_id")
            raw_result = row.get("result")

            if not raw_result:
                continue

            try:
                parsed_result = json.loads(raw_result)
            except Exception:
                logger.warning(
                    f"[HPA] Failed to parse result for assessment_id {assessment_id}"
                )
                continue

            assessment_name = normalize_hpa_name(assessment_id)

            formatted_items.append(
                {
                    "assessment_type": "wellness",
                    "assessment_name": assessment_name,
                    "payload": parsed_result,
                }
            )

        if formatted_items:
            logger.info(f" ✓ Formatted {len(formatted_items)} HPA assessment(s)")
        else:
            logger.warning(" ⚠ No valid HPA assessments after formatting")

        return formatted_items

    @staticmethod
    def format_all_data(raw_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Format all ingested ticket data into assessment items.

        Args:
            raw_data: Complete raw data from data ingestion pipeline

        Returns:
            List of formatted assessment items ready for agent processing
        """
        logger.info(f"Formatting data for ticket {raw_data.get('ticket_number')}...")

        assessment_items = []
        ticket_number = raw_data.get("ticket_number")

        # Format each data type
        formatters = [
            (
                "vitals",
                lambda: AssessmentDataFormatter.format_vitals(raw_data.get("vitals")),
            ),
            ("xray", lambda: AssessmentDataFormatter.format_xray(raw_data.get("xray"))),
            (
                "ultrasound",
                lambda: AssessmentDataFormatter.format_ultrasound(
                    raw_data.get("ultrasound")
                ),
            ),
            (
                "peplan",
                lambda: AssessmentDataFormatter.format_peplan(raw_data.get("peplan")),
            ),
            (
                "cpet",
                lambda: AssessmentDataFormatter.format_cpet_summary(
                    raw_data.get("cpet_summary"), ticket_number
                ),
            ),
            (
                "documents",
                lambda: AssessmentDataFormatter.format_documents(
                    raw_data.get("lab_reports")
                ),
            ),
            (
                "hpa_results",
                lambda: AssessmentDataFormatter.format_hpa_results(
                    raw_data.get("hpa_results")
                ),
            ),
        ]

        for name, formatter_func in formatters:
            try:
                formatted = formatter_func()
                if formatted:
                    if isinstance(formatted, list):
                        assessment_items.extend(formatted)
                    else:
                        assessment_items.append(formatted)
                    logger.info(f"  ✓ Formatted {name}")
                else:
                    logger.warning(f"  ⚠ No data for {name}")
            except Exception as e:
                logger.error(f"  ✗ Error formatting {name}: {e}")

        logger.info(f"✅ Formatted {len(assessment_items)} assessment items")
        return assessment_items

    @staticmethod
    def prepare_for_agent_input(assessment_items: List[Dict[str, Any]]) -> str:
        """
        Prepare formatted assessment items for agent input.

        Args:
            assessment_items: List of formatted assessment items

        Returns:
            JSON string suitable for agent input
        """
        return json.dumps(assessment_items, ensure_ascii=False, indent=2)


# Convenience function
def format_ticket_data(raw_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Format raw ticket data into assessment items.

    Args:
        raw_data: Raw data from ingestion pipeline

    Returns:
        List of formatted assessment items
    """
    return AssessmentDataFormatter.format_all_data(raw_data)
