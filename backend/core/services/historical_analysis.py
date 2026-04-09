"""
Historical health data analysis service for tracking health changes over time.
"""

import json
import logging
import time
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

from langchain.schema import HumanMessage, SystemMessage

from backend.api.schema.summary import AssessmentAnalysis, HistoricalAnalysisResponse
from backend.core.agents.workers import process_lab_documents
from backend.core.llm import get_llm
from backend.core.prompts.templates import (
    HISTORICAL_ASSESSMENT_ANALYSIS_PROMPT,
    HISTORICAL_LAB_ANALYSIS_PROMPT,
    HISTORICAL_OVERALL_ANALYSIS_PROMPT,
)
from backend.core.services.database_service import db_integration_service
from backend.core.utils.parallel import run_parallel

logger = logging.getLogger(__name__)


class HistoricalAnalysisService:
    """
    Service for analyzing historical health data across multiple tickets.

    Provides comprehensive LLM-based analysis of patient health data over time,
    including vitals, lab reports, imaging, and other assessments.
    """

    def __init__(self):
        """Initialize the historical analysis service."""
        self.llm = get_llm("supervisor", temperature=0.3)
        logger.debug("HistoricalAnalysisService initialized")

    def analyze_historical_trends(
        self,
        tickets: List[Dict[str, Any]],
        member_id: str,
        force_regenerate: bool = False,
    ) -> HistoricalAnalysisResponse:
        """
        Analyze historical health trends across all tickets.
        Args:
            tickets: List of ticket dicts with ticket_number and ticket_date
            member_id: Member identifier (required)
            force_regenerate: Bypass cache if True
        Returns:
            HistoricalAnalysisResponse with overall analysis and assessment-specific analyses
        """
        if not member_id:
            logger.error("analyze_historical_trends called without member_id")
            raise ValueError("member_id is required")

        logger.info(
            "Starting historical trends analysis for %d tickets, member_id=%s, force_regenerate=%s",
            len(tickets),
            member_id,
            force_regenerate,
        )
        start_time = time.time()

        # Limit to last 5 tickets
        tickets_to_analyze = tickets[:5]
        tickets_analyzed = [t["ticket_number"] for t in tickets_to_analyze]

        # Check cache
        if not force_regenerate:
            logger.debug("Checking database cache for existing analysis")
            existing_analysis = (
                db_integration_service.historical_service.get_latest_analysis(member_id)
            )
            if existing_analysis and set(existing_analysis.tickets_analyzed) == set(
                tickets_analyzed
            ):
                logger.info(
                    "Valid cached analysis found, analysis_id=%s", existing_analysis.id
                )
                _, assessment_analyses = (
                    db_integration_service.historical_service.get_analysis_with_assessments(
                        existing_analysis.id
                    )
                )

                return HistoricalAnalysisResponse(
                    overall_analysis=existing_analysis.overall_analysis,
                    assessment_analyses=[
                        AssessmentAnalysis(
                            assessment_type=aa.assessment_type,
                            assessment_name=aa.assessment_name,
                            analysis=aa.analysis_text,
                            ticket_count=aa.ticket_count,
                        )
                        for aa in assessment_analyses
                    ],
                    cached=True,
                )

        logger.info("No cached analysis found, generating new analysis")

        # Fetch ticket data in parallel
        all_tickets_data = self._fetch_tickets_data(tickets_to_analyze)
        if not all_tickets_data:
            logger.warning(
                "No valid ticket data found, member_id=%s, tickets_requested=%d",
                member_id,
                len(tickets_to_analyze),
            )
            return HistoricalAnalysisResponse(
                overall_analysis="No historical assessment data available for analysis.",
                assessment_analyses=[],
                cached=False,
            )

        logger.info("Successfully fetched %d valid tickets", len(all_tickets_data))

        # Group and analyze assessments
        assessment_groups = self._group_by_assessment(all_tickets_data)
        logger.info("Grouped assessments by type: %s", list(assessment_groups.keys()))

        assessment_analyses, token_usage = self._analyze_assessments(assessment_groups)

        # Generate overall analysis
        logger.debug("Generating overall integrated analysis")
        overall_analysis, overall_usage = self._generate_overall_analysis(
            assessment_analyses
        )

        if overall_usage:
            token_usage["input_tokens"] += overall_usage.get("input_tokens", 0) or 0
            token_usage["output_tokens"] += overall_usage.get("output_tokens", 0) or 0

        # Store results
        processing_time = time.time() - start_time
        logger.info(
            "Storing analysis in database, member_id=%s, processing_time=%.2f, input_tokens=%d, output_tokens=%d",
            member_id,
            processing_time,
            token_usage["input_tokens"],
            token_usage["output_tokens"],
        )

        # Convert to dict format for database storage
        assessment_analyses_dict = [
            {
                "assessment_type": aa.assessment_type,
                "assessment_name": aa.assessment_name,
                "analysis": aa.analysis,
                "ticket_count": aa.ticket_count,
            }
            for aa in assessment_analyses
        ]

        try:
            stored_analysis = db_integration_service.store_historical_analysis_result(
                member_id=member_id,
                overall_analysis=overall_analysis,
                tickets_analyzed=tickets_analyzed,
                assessment_analyses=assessment_analyses_dict,
                processing_time=processing_time,
                analysis_period_start=datetime.fromtimestamp(
                    start_time, tz=timezone.utc
                ),
                input_tokens=token_usage["input_tokens"],
                output_tokens=token_usage["output_tokens"],
            )
            logger.info(
                "Analysis stored successfully, analysis_id=%s", stored_analysis.id
            )
        except Exception as e:
            logger.error(
                "Failed to store analysis, member_id=%s, error=%s",
                member_id,
                str(e),
                exc_info=True,
            )

        logger.info("Historical analysis completed in %.2f seconds", processing_time)

        return HistoricalAnalysisResponse(
            overall_analysis=overall_analysis,
            assessment_analyses=assessment_analyses,
            cached=False,
        )

    def _fetch_tickets_data(
        self, tickets: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Fetch ticket data in parallel, filtering out tickets with no assessments.
        Args:
            tickets: List of ticket dicts with ticket_number and ticket_date
        Returns:
            List of valid ticket data dicts
        """
        from backend.core.data import fetch_ticket_data

        def fetch_single(ticket: Dict[str, Any]) -> Optional[Dict[str, Any]]:
            ticket_number = ticket["ticket_number"]
            try:
                data = fetch_ticket_data(ticket_number)

                # Check for any assessment data
                if any(
                    [
                        data.get(k)
                        for k in [
                            "vitals",
                            "cpet_summary",
                            "xray",
                            "ultrasound",
                            "peplan",
                            "lab_reports",
                            "hpa_results",
                        ]
                    ]
                ):
                    data["ticket_date"] = str(ticket.get("ticket_date", "Unknown"))
                    logger.debug("Fetched ticket data, ticket_number=%s", ticket_number)
                    return data

                logger.debug(
                    "Skipping ticket with no assessment data, ticket_number=%s",
                    ticket_number,
                )
            except Exception as e:
                logger.warning(
                    "Failed to fetch ticket, ticket_number=%s, error=%s",
                    ticket_number,
                    str(e),
                )

            return None

        logger.info("Fetching %d tickets in parallel", len(tickets))
        fetched = run_parallel(fetch_single, tickets, max_workers=5)
        valid = [d for d in fetched if d is not None]

        logger.info(
            "Fetch completed, requested=%d, valid=%d, skipped=%d",
            len(tickets),
            len(valid),
            len(tickets) - len(valid),
        )
        return valid

    def _group_by_assessment(
        self, all_tickets_data: List[Dict[str, Any]]
    ) -> Dict[str, List[Dict[str, Any]]]:
        """
        Group assessment data by type across all tickets.
        Args:
            all_tickets_data: List of ticket data dicts
        Returns:
            Dict mapping assessment types to lists of assessment data
        """
        grouped = {}

        for ticket in all_tickets_data:
            ticket_info = {
                "ticket_number": ticket.get("ticket_number"),
                "date": ticket.get("ticket_date", "Unknown"),
            }

            # Helper to add assessment
            def add(key: str, name: str, data: Any):
                if key not in grouped:
                    grouped[key] = []
                grouped[key].append(
                    {**ticket_info, "assessment_name": name, "data": data}
                )

            # Process each assessment type
            if ticket.get("vitals"):
                add("vitals", "Vitals", ticket["vitals"])
            if ticket.get("cpet_summary"):
                add("cpet", "CPET", ticket["cpet_summary"])
            if ticket.get("xray"):
                add("xray", "Chest X-Ray", ticket["xray"])

            ultrasound = ticket.get("ultrasound")
            if isinstance(ultrasound, dict) and ultrasound.get("ultrasound"):
                add("ultrasound", "Ultrasound", ultrasound["ultrasound"])

            if ticket.get("peplan"):
                add("physical_exam", "Physical Examination Plan", ticket["peplan"])

            labs = ticket.get("lab_reports")
            if labs and len(labs) > 0:
                add("lab_reports", "Lab Reports", labs)

            hpa = ticket.get("hpa_results")
            if hpa and isinstance(hpa, list):
                for h in hpa:
                    if h.get("result"):
                        add("wellness", "HPA", h["result"])

        logger.debug(
            "Grouped %d assessment types: %s", len(grouped), list(grouped.keys())
        )
        return grouped

    def _analyze_assessments(
        self, assessment_groups: Dict[str, List[Dict[str, Any]]]
    ) -> Tuple[List[AssessmentAnalysis], Dict[str, int]]:
        """
        Analyze all assessment types in parallel.
        Args:
            assessment_groups: Dict mapping assessment types to data lists
        Returns:
            Tuple of (list of AssessmentAnalysis objects, aggregated token usage dict)
        """

        def analyze_single(
            assessment_type: str, data: List[Dict[str, Any]]
        ) -> Optional[AssessmentAnalysis]:
            try:
                logger.debug(
                    "Analyzing assessment_type=%s, ticket_count=%d",
                    assessment_type,
                    len(data),
                )
                analysis_text, usage = self._analyze_assessment_type(
                    assessment_type, data
                )

                return (
                    AssessmentAnalysis(
                        assessment_type=assessment_type,
                        assessment_name=data[0].get("assessment_name", assessment_type),
                        analysis=analysis_text,
                        ticket_count=len(data),
                    ),
                    usage,
                )
            except Exception as e:
                logger.error(
                    "Assessment analysis failed, type=%s, error=%s",
                    assessment_type,
                    str(e),
                    exc_info=True,
                )
                return None, None

        logger.info("Analyzing %d assessment types in parallel", len(assessment_groups))

        # Execute in parallel and collect results with usage
        results_with_usage = {}
        for assessment_type, data in assessment_groups.items():
            result, usage = analyze_single(assessment_type, data)
            if result:
                results_with_usage[assessment_type] = (result, usage)

        analyses = [r[0] for r in results_with_usage.values()]
        logger.info(
            "Analysis completed, successful=%d, failed=%d",
            len(analyses),
            len(assessment_groups) - len(analyses),
        )

        # Aggregate token usage
        token_usage = {"input_tokens": 0, "output_tokens": 0}
        for _, usage in results_with_usage.values():
            if usage:
                token_usage["input_tokens"] += usage.get("input_tokens", 0) or 0
                token_usage["output_tokens"] += usage.get("output_tokens", 0) or 0

        return analyses, token_usage

    def _analyze_assessment_type(
        self, assessment_type: str, assessment_data: List[Dict[str, Any]]
    ) -> Tuple[str, Optional[Dict[str, int]]]:
        """
        Analyze a specific assessment type using LLM or specialized processing.
        Args:
            assessment_type: Type of assessment (vitals, cpet, xray, lab_reports, etc.)
            assessment_data: List of assessment data across tickets
        Returns:
            Tuple of (analysis text, usage metadata dict or None)
        """
        logger.debug("Analyzing assessment_type=%s", assessment_type)

        # Lab reports use specialized PDF processing
        if assessment_type == "lab_reports":
            all_docs = [
                {
                    "ticket_number": item.get("ticket_number", "Unknown"),
                    "date": item.get("date", "Unknown"),
                    "content_ref": doc.get("content_ref"),
                    "file_name": doc.get("file_name", "lab_report.pdf"),
                }
                for item in assessment_data
                for doc in item.get("data", [])
            ]

            if not all_docs:
                logger.warning("No lab documents found")
                return "No lab report data available for historical analysis.", None

            logger.info("Processing %d lab documents", len(all_docs))
            result = process_lab_documents(
                all_docs, prompt_instructions=HISTORICAL_LAB_ANALYSIS_PROMPT
            )
            return result["output"], None

        # Standard assessment analysis
        formatted_entries = [
            f"**Ticket {item.get('ticket_number', 'Unknown')} ({item.get('date', 'Unknown')})**\n"
            f"{self._format_data(item.get('data', {}))}"
            for item in assessment_data
        ]

        if not formatted_entries:
            logger.warning("No data for assessment_type=%s", assessment_type)
            return f"No {assessment_type} data available for analysis.", None

        system_prompt = HISTORICAL_ASSESSMENT_ANALYSIS_PROMPT(assessment_type)
        user_prompt = (
            f"Analyze the following {assessment_type} data across {len(assessment_data)} visits:\n\n"
            f"{chr(10).join(formatted_entries)}\n\nProvide a concise longitudinal analysis."
        )

        try:
            response = self.llm.invoke(
                [
                    SystemMessage(content=system_prompt),
                    HumanMessage(content=user_prompt),
                ]
            )
            logger.debug(
                "LLM analysis completed for assessment_type=%s", assessment_type
            )
            return response.content, getattr(response, "usage_metadata", None)
        except Exception as e:
            logger.error(
                "LLM invocation failed, assessment_type=%s, error=%s",
                assessment_type,
                str(e),
                exc_info=True,
            )
            return f"Unable to analyze {assessment_type} due to an error.", None

    def _format_data(self, data: Any) -> str:
        """
        Format assessment data for LLM analysis.
        Args:
            data: Assessment data (dict, list, or primitive)
        Returns:
            Formatted string representation
        """
        if isinstance(data, dict):
            return "\n".join(
                f"  {k}: {json.dumps(v, indent=2) if isinstance(v, dict) else v}"
                for k, v in data.items()
            )
        elif isinstance(data, list):
            if not data:
                return "  No data available"

            lines = []
            for idx, item in enumerate(data, 1):
                lines.append(f"  Report {idx}:")
                if isinstance(item, dict):
                    for k, v in item.items():
                        val = (
                            json.dumps(v, indent=4)
                            if isinstance(v, dict)
                            else ", ".join(map(str, v)) if isinstance(v, list) else v
                        )
                        lines.append(f"    {k}: {val}")
                else:
                    lines[-1] += f" {item}"
            return "\n".join(lines)
        else:
            return f"  {str(data)}"

    def _generate_overall_analysis(
        self, assessment_analyses: List[AssessmentAnalysis]
    ) -> Tuple[str, Optional[Dict[str, int]]]:
        """
        Generate integrated overall analysis from individual assessments.
        Args:
            assessment_analyses: List of AssessmentAnalysis objects
        Returns:
            Tuple of (overall analysis text, usage metadata dict or None)
        """
        logger.debug("Generating overall integrated analysis")

        analyses_text = "\n\n".join(
            f"### {a.assessment_name} Analysis\n{a.analysis}"
            for a in assessment_analyses
        )

        user_prompt = (
            f"Based on the following individual assessment analyses:\n\n{analyses_text}\n\n"
            f"Provide an integrated overall historical analysis that synthesizes "
            f"these findings into a cohesive clinical picture."
        )

        try:
            response = self.llm.invoke(
                [
                    SystemMessage(content=HISTORICAL_OVERALL_ANALYSIS_PROMPT),
                    HumanMessage(content=user_prompt),
                ]
            )
            logger.debug("Overall analysis generated successfully")
            return response.content, getattr(response, "usage_metadata", None)
        except Exception as e:
            logger.error(
                "Failed to generate overall analysis, error=%s", str(e), exc_info=True
            )
            return (
                "Unable to generate overall historical analysis due to an error.",
                None,
            )


@lru_cache(maxsize=1)
def get_historical_analysis_service() -> HistoricalAnalysisService:
    """
    Get cached singleton instance of HistoricalAnalysisService.
    Returns:
        HistoricalAnalysisService instance
    """
    return HistoricalAnalysisService()
