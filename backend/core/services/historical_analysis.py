"""
Historical health data analysis service for tracking health changes over time.
"""

import logging
import time
from functools import lru_cache
from typing import Any, Dict, List

from langchain.schema import HumanMessage, SystemMessage

from backend.core.agents.workers import process_lab_documents
from backend.core.llm import get_llm
from backend.core.prompts.templates import (
    HISTORICAL_ASSESSMENT_ANALYSIS_PROMPT,
    HISTORICAL_OVERALL_ANALYSIS_PROMPT,
)
from backend.core.services.database_service import db_integration_service
from backend.core.utils.parallel import run_parallel, run_parallel_dict

logger = logging.getLogger(__name__)


class HistoricalAnalysisService:
    """Service for analyzing historical health data across multiple tickets."""

    def __init__(self):
        """Initialize the historical analysis service."""
        self.llm = get_llm("supervisor", temperature=0.3)

        self._user_fetch_cache: Dict[str, Any] = {}

        self._assessment_registry = {
            "vitals": {"group": "ticket"},
            "cpet": {"group": "ticket"},
            "xray": {"group": "ticket"},
            "ultrasound": {"group": "ticket"},
            "physical_exam": {"group": "ticket"},
            "lab_reports": {"group": "ticket"},
            "hpa_results": {"group": "user"},
        }

    def analyze_historical_trends(
        self,
        tickets: List[Dict[str, Any]],
        member_id: str = None,
        force_regenerate: bool = False,
    ) -> Dict[str, Any]:
        """
        Analyze historical health trends by assessment type across all tickets.
        Checks database cache first, generates new analysis if not found.

        Args:
            tickets: List of ticket numbers and dates
            member_id: Member ID for database storage
            latest_ticket_data: Optional data for the latest ticket to avoid re-fetching

        Returns:
            Dictionary with overall analysis and assessment-wise summaries
        """
        # Import here to avoid circular dependency
        from backend.core.data import fetch_ticket_data

        logger.info(f"Analyzing historical trends for {len(tickets)} tickets...")
        start_time = time.time()

        # Validate member_id
        if not member_id:
            logger.error("member_id is required for historical analysis")
            raise ValueError("member_id is required")

        logger.info(f"Processing historical analysis for member_id: {member_id}")

        # Check if historical analysis already exists in database
        logger.info("Checking database cache for historical analysis...")

        # Create a hash of the input data for cache validation
        tickets_analyzed = [t["ticket_number"] for t in tickets[:5]]

        if not force_regenerate:
            existing_analysis = (
                db_integration_service.historical_service.get_latest_analysis(member_id)
            )
            if existing_analysis and set(existing_analysis.tickets_analyzed) == set(
                tickets_analyzed
            ):
                logger.info(
                    f"✅ Found cached historical analysis for member {member_id}"
                )
                # Get assessment analyses
                _, assessment_analyses = (
                    db_integration_service.historical_service.get_analysis_with_assessments(
                        existing_analysis.id
                    )
                )

                return {
                    "overall_analysis": existing_analysis.overall_analysis,
                    "assessment_analyses": [
                        {
                            "assessment_type": aa.assessment_type,
                            "assessment_name": aa.assessment_name,
                            "analysis": aa.analysis_text,
                            "ticket_count": aa.ticket_count,
                        }
                        for aa in assessment_analyses
                    ],
                    "cached": True,
                }

        logger.info(
            "No cached analysis found or tickets have changed. Generating new analysis..."
        )

        # Limit to last 5 tickets for analysis
        tickets_to_analyze = tickets[:5]

        # Fetch all ticket data in parallel
        def fetch_single_ticket(ticket):
            """Fetch data for a single ticket."""
            ticket_num = ticket["ticket_number"]
            ticket_date = ticket.get("ticket_date", "Unknown")

            try:
                # Fetch raw data for this ticket
                data = fetch_ticket_data(ticket_num)

                # Check if ticket has any meaningful assessment data
                has_data = any(
                    [
                        data.get("vitals"),
                        data.get("cpet_summary"),
                        data.get("xray"),
                        data.get("ultrasound"),
                        data.get("peplan"),
                        data.get("lab_reports"),
                        data.get("hpa_results"),
                    ]
                )

                if not has_data:
                    logger.info(
                        f"⚠️  Skipping ticket {ticket_num} - no assessment data available"
                    )
                    return None

                data["ticket_date"] = str(ticket_date)
                return data

            except Exception as e:
                logger.warning(f"Could not fetch data for ticket {ticket_num}: {e}")
                return None

        logger.info(
            f"Fetching data for {len(tickets_to_analyze)} tickets in parallel..."
        )
        fetched_data = run_parallel(
            fetch_single_ticket, tickets_to_analyze, max_workers=5
        )

        # Filter out None results (tickets that were skipped or failed)
        all_tickets_data = [data for data in fetched_data if data is not None]

        # Check if we have any valid tickets
        if not all_tickets_data:
            logger.warning(
                "No tickets with valid assessment data found for historical analysis"
            )
            return {
                "overall_analysis": "No historical assessment data available for analysis.",
                "assessment_analyses": [],
            }

        logger.info(f"Processing {len(all_tickets_data)} tickets with valid data")

        # Group data by assessment type
        assessment_groups = self._group_by_assessment(all_tickets_data)

        # Generate analysis for each assessment type in parallel
        def analyze_single_assessment(assessment_type, assessment_data):
            """Analyze a single assessment type."""
            try:
                logger.info(
                    f"Analyzing {assessment_type} across {len(assessment_data)} tickets..."
                )
                analysis, usage = self._analyze_assessment_type(
                    assessment_type=assessment_type, assessment_data=assessment_data
                )

                return {
                    "assessment_type": assessment_type,
                    "assessment_name": assessment_data[0].get(
                        "assessment_name", assessment_type
                    ),
                    "analysis": analysis,
                    "ticket_count": len(assessment_data),
                    "_usage": usage,
                }
            except Exception as e:
                logger.warning(f"Could not analyze {assessment_type}: {e}")
                return None

        logger.info(
            f"Analyzing {len(assessment_groups)} assessment types in parallel..."
        )

        results = run_parallel_dict(
            analyze_single_assessment,
            assessment_groups,
            max_workers=len(assessment_groups),  # Process all assessments in parallel
        )

        # Filter out None results (failed analyses)
        assessment_analyses = [
            result for result in results.values() if result is not None
        ]

        # Aggregate token usage from parallel assessment analyses
        total_input_tokens = 0
        total_output_tokens = 0
        for analysis in assessment_analyses:
            usage = analysis.pop("_usage", None)
            if usage:
                total_input_tokens += usage.get("input_tokens", 0) or 0
                total_output_tokens += usage.get("output_tokens", 0) or 0

        # Generate overall summary using individual assessments
        overall_analysis, overall_usage = self._generate_overall_analysis(
            assessment_analyses
        )
        if overall_usage:
            total_input_tokens += overall_usage.get("input_tokens", 0) or 0
            total_output_tokens += overall_usage.get("output_tokens", 0) or 0

        # Store historical analysis in database
        processing_time = time.time() - start_time
        logger.info(
            f"Storing historical analysis in database (processing time: {processing_time:.2f}s)..."
        )
        logger.info(
            f"Historical analysis token usage: input={total_input_tokens}, output={total_output_tokens}"
        )
        from datetime import datetime, timezone

        try:
            stored_analysis = db_integration_service.store_historical_analysis_result(
                member_id=member_id,
                overall_analysis=overall_analysis,
                tickets_analyzed=tickets_analyzed,
                assessment_analyses=assessment_analyses,
                processing_time=processing_time,
                analysis_period_start=datetime.fromtimestamp(
                    start_time, tz=timezone.utc
                ),
                input_tokens=total_input_tokens,
                output_tokens=total_output_tokens,
            )
            logger.info(
                f"✅ Historical analysis stored in database with ID: {stored_analysis.id}"
            )
        except Exception as e:
            logger.error(f"⚠️  Failed to store historical analysis in database: {e}")
            # Continue anyway - don't fail the request if database storage fails

        logger.info("✅ Historical analysis complete")
        return {
            "overall_analysis": overall_analysis,
            "assessment_analyses": assessment_analyses,
            "cached": False,
        }

    def _group_by_assessment(
        self, all_tickets_data: List[Dict[str, Any]]
    ) -> Dict[str, List[Dict[str, Any]]]:
        """
        Group assessment data by type across all tickets.

        Args:
            all_tickets_data: List of ticket data dictionaries

        Returns:
            Dictionary mapping assessment types to their data across tickets
        """
        grouped = {}

        for t in all_tickets_data:
            ticket_num = t.get("ticket_number")
            ticket_date = t.get("ticket_date", "Unknown")

            def add(group_key, assessment_name, data):
                grouped.setdefault(group_key, []).append(
                    {
                        "ticket_number": ticket_num,
                        "date": ticket_date,
                        "assessment_name": assessment_name,
                        "data": data,
                    }
                )

            # Vitals
            if t.get("vitals"):
                add("vitals", "Vitals", t["vitals"])

            # CPET
            if t.get("cpet_summary"):
                add("cpet", "CPET", t["cpet_summary"])

            # X-ray
            if t.get("xray"):
                add("xray", "Chest X-Ray", t["xray"])

            # Ultrasound (nested key check)
            us = t.get("ultrasound")
            if isinstance(us, dict) and us.get("ultrasound"):
                add("ultrasound", "Ultrasound", us["ultrasound"])

            # Physical Examination Plan
            if t.get("peplan"):
                add("physical_exam", "Physical Examination Plan", t["peplan"])

            # Lab Reports (non-empty only)
            labs = t.get("lab_reports")
            if labs and len(labs) > 0:
                add("lab_reports", "Lab Reports", labs)

            # HPA Results
            hpa_results = t.get("hpa_results")
            if hpa_results and isinstance(hpa_results, list):
                for hpa in hpa_results:
                    assessment_id = hpa.get("assessment_id")
                    result = hpa.get("result")

                    if not result:
                        continue

                    # Attach HPA to timeline using latest ticket context
                    add("wellness", "HPA", result)

        logger.debug(f"Grouped assessments: {list(grouped.keys())}")
        return grouped

    def _analyze_lab_reports_historical(self, lab_docs: List[Dict[str, Any]]) -> str:
        """
        Analyze multiple lab report PDFs for historical trends.
        Uploads PDFs to OpenAI Assistants and requests longitudinal analysis.
        Args:
            lab_docs: List of dicts with ticket_number, date, content_ref, file_name
        Returns:
            Longitudinal trend analysis text
        """
        from backend.core.prompts.templates import HISTORICAL_LAB_ANALYSIS_PROMPT

        analysis = process_lab_documents(
            lab_docs, prompt_instructions=HISTORICAL_LAB_ANALYSIS_PROMPT
        )

        return analysis["output"]

    def _analyze_assessment_type(
        self, assessment_type: str, assessment_data: List[Dict[str, Any]]
    ) -> tuple:
        """
        Analyze a specific assessment type across multiple tickets.
        Args:
            assessment_type: Type of assessment (vitals, cpet, xray, lab_reports, etc.)
            assessment_data: List of assessment data across tickets
        Returns:
            Tuple of (analysis_text, usage_metadata)
        """

        system_prompt = HISTORICAL_ASSESSMENT_ANALYSIS_PROMPT(assessment_type)

        try:
            if assessment_type == "lab_reports":
                all_lab_docs = []

                for item in assessment_data:
                    ticket_number = item.get("ticket_number", "Unknown")
                    ticket_date = item.get("date", "Unknown")

                    for lab_doc in item.get("data", []):
                        all_lab_docs.append(
                            {
                                "ticket_number": ticket_number,
                                "date": ticket_date,
                                "content_ref": lab_doc.get("content_ref"),
                                "file_name": lab_doc.get("file_name", "lab_report.pdf"),
                            }
                        )

                if not all_lab_docs:
                    return "No lab report data available for historical analysis.", None

                data_text = self._analyze_lab_reports_historical(all_lab_docs)
                # Lab reports use OpenAI Assistants API — no LangChain usage_metadata
                return data_text, None
            else:
                formatted_entries = []

                for item in assessment_data:
                    ticket_number = item.get("ticket_number", "Unknown")
                    ticket_date = item.get("date", "Unknown")
                    formatted_data = self._format_assessment_data(item.get("data", {}))

                    formatted_entries.append(
                        f"**Ticket {ticket_number} ({ticket_date})**\n{formatted_data}"
                    )

                if not formatted_entries:
                    return f"No {assessment_type} data available for analysis.", None

                data_text = "\n\n".join(formatted_entries)

            # -------------------------
            # LLM PROMPT
            # -------------------------
            user_prompt = f"""
    Analyze the following {assessment_type} data across {len(assessment_data)} visits:

    {data_text}

    Provide a concise longitudinal analysis."""

            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_prompt),
            ]

            response = self.llm.invoke(messages)
            usage = getattr(response, "usage_metadata", None)
            return response.content, usage

        except Exception as e:
            logger.error(f"Error analyzing {assessment_type}: {e}")
            return f"Unable to analyze {assessment_type} due to an error.", None

    def _format_assessment_data(self, data: Any) -> str:
        """
        Format assessment data for LLM analysis.
        Args:
            data: Assessment data (can be dict, list, or other types)
        Returns:
            Formatted string
        """
        import json

        # Handle different data types
        if isinstance(data, dict):
            # Pretty print dictionary
            formatted = []
            for key, value in data.items():
                if isinstance(value, dict):
                    formatted.append(f"  {key}: {json.dumps(value, indent=2)}")
                else:
                    formatted.append(f"  {key}: {value}")
            return "\n".join(formatted)

        elif isinstance(data, list):
            # Handle list data (e.g., lab reports, physical exam plans)
            if not data:
                return "  No data available"

            # Format each item in the list
            formatted = []
            for idx, item in enumerate(data, 1):
                if isinstance(item, dict):
                    formatted.append(f"  Report {idx}:")
                    for key, value in item.items():
                        if isinstance(value, dict):
                            formatted.append(
                                f"    {key}: {json.dumps(value, indent=4)}"
                            )
                        elif isinstance(value, list):
                            formatted.append(
                                f"    {key}: {', '.join(str(v) for v in value) if value else 'None'}"
                            )
                        else:
                            formatted.append(f"    {key}: {value}")
                else:
                    formatted.append(f"  Report {idx}: {item}")
            return "\n".join(formatted)

        else:
            # Handle other types (strings, numbers, etc.)
            return f"  {str(data)}"

    def _generate_overall_analysis(
        self, assessment_analyses: List[Dict[str, Any]]
    ) -> tuple:
        """
        Generate overall historical analysis from assessment-specific analyses.
        Args:
            assessment_analyses: List of individual assessment analyses
        Returns:
            Tuple of (overall_analysis_text, usage_metadata)
        """
        # Get system prompt from templates
        system_prompt = HISTORICAL_OVERALL_ANALYSIS_PROMPT

        # Format assessment analyses
        analyses_text = "\n\n".join(
            [
                f"### {analysis['assessment_name']} Analysis\n{analysis['analysis']}"
                for analysis in assessment_analyses
            ]
        )

        user_prompt = f"""Based on the following individual assessment analyses across multiple visits:

{analyses_text}

Please provide an integrated overall historical analysis that synthesizes these findings into a cohesive clinical picture."""

        try:
            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_prompt),
            ]

            response = self.llm.invoke(messages)
            usage = getattr(response, "usage_metadata", None)
            return response.content, usage

        except Exception as e:
            logger.error(f"Error generating overall analysis: {e}")
            return (
                "Unable to generate overall historical analysis due to an error.",
                None,
            )


# Convenience function
@lru_cache(maxsize=1)
def get_historical_analysis_service() -> HistoricalAnalysisService:
    """
    Get a cached instance of the HistoricalAnalysisService.

    Returns:
        HistoricalAnalysisService instance
    """
    return HistoricalAnalysisService()
