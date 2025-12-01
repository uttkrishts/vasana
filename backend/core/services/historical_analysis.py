"""
Historical health data analysis service for tracking health changes over time.
"""

import hashlib
import logging
import sys
import time
from typing import Any, AsyncGenerator, Dict, List

from langchain.schema import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from backend.config.settings import settings
from backend.core.agents.summary_store import get_summary_store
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
        self.llm = ChatOpenAI(
            model=settings.openai.model_supervisor,
            temperature=0.3,
            api_key=settings.openai.api_key,
            timeout=settings.openai.timeout,
            max_retries=settings.openai.max_retries,
        )

    def analyze_historical_trends(
        self,
        tickets: List[Dict[str, Any]],
        latest_summary: str,
        member_id: str = None,
        force_regenerate: bool = False,
        latest_ticket_data: Dict[str, Any] = None,
    ) -> Dict[str, Any]:
        """
        Analyze historical health trends by assessment type across all tickets.
        Checks database cache first, generates new analysis if not found.

        Args:
            tickets: List of ticket numbers and dates
            latest_summary: The generated summary for the latest ticket
            member_id: Member ID for database storage
            latest_ticket_data: Optional data for the latest ticket to avoid re-fetching

        Returns:
            Dictionary with overall analysis and assessment-wise summaries
        """
        # Import here to avoid circular dependency
        from backend.core.data import fetch_ticket_data

        logger.info(f"Analyzing historical trends for {len(tickets)} tickets...")
        start_time = time.time()

        # Extract member_id from tickets if not provided
        if not member_id and tickets:
            # Try to get member_id from the first ticket
            first_ticket_num = tickets[0]["ticket_number"]
            try:
                if (
                    latest_ticket_data
                    and latest_ticket_data.get("ticket_number") == first_ticket_num
                ):
                    first_ticket_data = latest_ticket_data
                else:
                    first_ticket_data = fetch_ticket_data(first_ticket_num)
                member_id = str(
                    first_ticket_data.get("user_id")
                    or first_ticket_data.get("patient_id")
                    or first_ticket_data.get("member_id", "")
                )
                if not member_id:
                    member_id = f"ticket_{first_ticket_num}"
            except Exception as e:
                logger.warning(
                    f"Could not extract member_id from ticket {first_ticket_num}: {e}"
                )
                member_id = f"ticket_{first_ticket_num}"

        logger.info(f"Processing historical analysis for member_id: {member_id}")

        # Check if historical analysis already exists in database
        logger.info("Checking database cache for historical analysis...")

        # Create a hash of the input data for cache validation
        tickets_analyzed = [t["ticket_number"] for t in tickets[:5]]
        cache_key = f"{member_id}_{sorted(tickets_analyzed)}_{hashlib.sha256(latest_summary.encode()).hexdigest()[:16]}"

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
                if (
                    latest_ticket_data
                    and latest_ticket_data.get("ticket_number") == ticket_num
                ):
                    data = latest_ticket_data
                else:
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
                analysis = self._analyze_assessment_type(
                    assessment_type=assessment_type, assessment_data=assessment_data
                )

                return {
                    "assessment_type": assessment_type,
                    "assessment_name": assessment_data[0].get(
                        "assessment_name", assessment_type
                    ),
                    "analysis": analysis,
                    "ticket_count": len(assessment_data),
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

        # Generate overall summary using individual assessments
        overall_analysis = self._generate_overall_analysis(
            assessment_analyses, latest_summary
        )

        # Store historical analysis in database
        processing_time = time.time() - start_time
        logger.info(
            f"Storing historical analysis in database (processing time: {processing_time:.2f}s)..."
        )

        try:
            stored_analysis = db_integration_service.store_historical_analysis_result(
                member_id=member_id,
                overall_analysis=overall_analysis,
                tickets_analyzed=tickets_analyzed,
                assessment_analyses=assessment_analyses,
                processing_time=processing_time,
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
        }

    async def analyze_historical_trends_stream(
        self, tickets: List[Dict[str, Any]], latest_summary: str, member_id: str = None
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """
        Analyze historical health trends with streaming progress updates.

        Args:
            tickets: List of ticket numbers and dates
            latest_summary: The generated summary for the latest ticket

        Yields:
            Progress updates with real-time status
        """
        from backend.core.data import fetch_ticket_data

        start_time = time.time()
        logger.info(
            f"🚀 Starting streaming historical analysis for {len(tickets)} tickets"
        )

        try:
            # Step 1: Fetch tickets data
            yield {
                "type": "progress",
                "step": 1,
                "total_steps": 5,
                "message": "📋 Fetching historical ticket data...",
                "detail": f"Processing {len(tickets)} tickets",
                "progress": 10,
            }

            tickets_to_analyze = tickets[:5]

            def fetch_single_ticket(ticket):
                ticket_num = ticket["ticket_number"]
                ticket_date = ticket.get("ticket_date", "Unknown")
                try:
                    data = fetch_ticket_data(ticket_num)
                    has_data = any(
                        [
                            data.get("vitals"),
                            data.get("cpet_summary"),
                            data.get("xray"),
                            data.get("ultrasound"),
                            data.get("peplan"),
                            data.get("lab_reports"),
                        ]
                    )
                    if not has_data:
                        return None
                    data["ticket_date"] = str(ticket_date)
                    return data
                except Exception as e:
                    logger.warning(f"Could not fetch ticket {ticket_num}: {e}")
                    return None

            # Track fetch progress
            completed_fetches = [0]
            total_fetches = len(tickets_to_analyze)

            def fetch_progress_callback(completed, total):
                completed_fetches[0] = completed

            fetched_data = run_parallel(
                fetch_single_ticket,
                tickets_to_analyze,
                max_workers=5,
                progress_callback=fetch_progress_callback,
            )

            yield {
                "type": "progress",
                "step": 1,
                "total_steps": 5,
                "message": f"✅ Fetched {completed_fetches[0]}/{total_fetches} tickets",
                "progress": 20,
            }

            all_tickets_data = [data for data in fetched_data if data is not None]

            if not all_tickets_data:
                yield {
                    "type": "complete",
                    "message": "No historical data available",
                    "progress": 100,
                    "result": {
                        "overall_analysis": "No historical assessment data available for analysis.",
                        "assessment_analyses": [],
                    },
                }
                return

            # Step 2: Group by assessment type
            yield {
                "type": "progress",
                "step": 2,
                "total_steps": 5,
                "message": "🗂️ Organizing assessments by type...",
                "detail": f"Processing {len(all_tickets_data)} valid tickets",
                "progress": 30,
            }

            assessment_groups = self._group_by_assessment(all_tickets_data)

            yield {
                "type": "progress",
                "step": 2,
                "total_steps": 5,
                "message": f"✅ Organized into {len(assessment_groups)} assessment types",
                "progress": 40,
            }

            # Step 3: Analyze each assessment type
            yield {
                "type": "progress",
                "step": 3,
                "total_steps": 5,
                "message": "🧠 Analyzing trends by assessment type...",
                "detail": "Parallel analysis in progress",
                "progress": 50,
            }

            def analyze_single_assessment(assessment_type, assessment_data):
                try:
                    analysis = self._analyze_assessment_type(
                        assessment_type=assessment_type, assessment_data=assessment_data
                    )
                    return {
                        "assessment_type": assessment_type,
                        "assessment_name": assessment_data[0].get(
                            "assessment_name", assessment_type
                        ),
                        "analysis": analysis,
                        "ticket_count": len(assessment_data),
                    }
                except Exception as e:
                    logger.warning(f"Could not analyze {assessment_type}: {e}")
                    return None

            # Track analysis progress
            completed_analyses = [0]
            total_analyses = len(assessment_groups)

            def analysis_progress_callback(completed, total):
                completed_analyses[0] = completed

            results = run_parallel_dict(
                analyze_single_assessment,
                assessment_groups,
                max_workers=len(assessment_groups),
                progress_callback=analysis_progress_callback,
            )

            yield {
                "type": "progress",
                "step": 3,
                "total_steps": 5,
                "message": f"✅ Analyzed {completed_analyses[0]}/{total_analyses} assessment types",
                "progress": 65,
            }

            assessment_analyses = [
                result for result in results.values() if result is not None
            ]

            # Step 4: Generate overall synthesis
            yield {
                "type": "progress",
                "step": 4,
                "total_steps": 5,
                "message": "🔬 Synthesizing overall health trends...",
                "detail": "Integrating findings across all assessments",
                "progress": 75,
            }

            overall_analysis = self._generate_overall_analysis(
                assessment_analyses, latest_summary
            )

            yield {
                "type": "progress",
                "step": 4,
                "total_steps": 5,
                "message": "✅ Overall analysis complete",
                "progress": 90,
            }

            # Step 5: Complete
            elapsed_time = time.time() - start_time
            result = {
                "overall_analysis": overall_analysis,
                "assessment_analyses": assessment_analyses,
            }

            yield {
                "type": "complete",
                "message": f"🎉 Historical analysis complete in {elapsed_time:.1f}s",
                "progress": 100,
                "elapsed_time": elapsed_time,
                "result": result,
            }

        except Exception as e:
            logger.exception("Error in streaming historical analysis")
            yield {
                "type": "error",
                "message": f"❌ Error: {str(e)}",
                "detail": "Please try again or contact support",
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

        for ticket_data in all_tickets_data:
            ticket_num = ticket_data.get("ticket_number")
            ticket_date = ticket_data.get("ticket_date", "Unknown")

            # Group Vitals
            if ticket_data.get("vitals"):
                if "vitals" not in grouped:
                    grouped["vitals"] = []
                grouped["vitals"].append(
                    {
                        "ticket_number": ticket_num,
                        "date": ticket_date,
                        "assessment_name": "Vitals",
                        "data": ticket_data["vitals"],
                    }
                )

            # Group CPET
            if ticket_data.get("cpet_summary"):
                if "cpet" not in grouped:
                    grouped["cpet"] = []
                grouped["cpet"].append(
                    {
                        "ticket_number": ticket_num,
                        "date": ticket_date,
                        "assessment_name": "CPET",
                        "data": ticket_data["cpet_summary"],
                    }
                )

            # Group X-ray
            if ticket_data.get("xray"):
                if "xray" not in grouped:
                    grouped["xray"] = []
                grouped["xray"].append(
                    {
                        "ticket_number": ticket_num,
                        "date": ticket_date,
                        "assessment_name": "Chest X-Ray",
                        "data": ticket_data["xray"],
                    }
                )

            # Group Ultrasound
            if ticket_data.get("ultrasound"):
                if "ultrasound" not in grouped:
                    grouped["ultrasound"] = []
                us_data = ticket_data["ultrasound"]
                if isinstance(us_data, dict) and us_data.get("ultrasound"):
                    grouped["ultrasound"].append(
                        {
                            "ticket_number": ticket_num,
                            "date": ticket_date,
                            "assessment_name": "Ultrasound",
                            "data": us_data["ultrasound"],
                        }
                    )

            # Group Physical Examination Plans (correct field name: 'peplan')
            if ticket_data.get("peplan"):
                if "physical_exam" not in grouped:
                    grouped["physical_exam"] = []
                grouped["physical_exam"].append(
                    {
                        "ticket_number": ticket_num,
                        "date": ticket_date,
                        "assessment_name": "Physical Examination Plan",
                        "data": ticket_data["peplan"],
                    }
                )

            # Group Lab Reports
            if ticket_data.get("lab_reports"):
                lab_reports = ticket_data["lab_reports"]
                # Only include if there are actual reports
                if lab_reports and len(lab_reports) > 0:
                    if "lab_reports" not in grouped:
                        grouped["lab_reports"] = []
                    grouped["lab_reports"].append(
                        {
                            "ticket_number": ticket_num,
                            "date": ticket_date,
                            "assessment_name": "Lab Reports",
                            "data": lab_reports,
                        }
                    )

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
        import io

        from openai import OpenAI

        openai_client = OpenAI(api_key=settings.openai.api_key)
        store = get_summary_store()

        # Upload all PDFs to OpenAI
        uploaded_files = []
        for doc in lab_docs:
            try:
                content_ref = doc.get("content_ref")
                if not content_ref:
                    logger.warning(f"No content_ref for {doc.get('file_name')}")
                    continue

                pdf_content = store.resolve(content_ref)
                if not pdf_content or not isinstance(pdf_content, bytes):
                    logger.warning(f"Could not resolve PDF for {doc.get('file_name')}")
                    continue

                # Upload to OpenAI
                filename = doc.get("file_name", "lab_report.pdf")

                pdf_file = io.BytesIO(pdf_content)
                pdf_file.name = filename

                file_response = openai_client.files.create(
                    file=pdf_file, purpose="assistants"
                )

                uploaded_files.append(
                    {
                        "file_id": file_response.id,
                        "filename": filename,
                        "ticket": doc.get("ticket_number"),
                        "date": doc.get("date", "Unknown"),
                    }
                )

            except Exception as e:
                logger.error(f"Error uploading {doc.get('file_name')}: {e}")

        if not uploaded_files:
            return "No laboratory reports available for historical analysis."

        # Create assistant for historical trend analysis
        try:

            # Import prompt for historical lab analysis
            from backend.core.prompts.templates import HISTORICAL_LAB_ANALYSIS_PROMPT

            assistant = openai_client.beta.assistants.create(
                name="Lab Historical Trend Analyzer",
                instructions=HISTORICAL_LAB_ANALYSIS_PROMPT,
                model="gpt-4.1",
                tools=[{"type": "file_search"}],
                temperature=settings.openai.temperature_worker,
            )

            # Create thread
            thread = openai_client.beta.threads.create()

            # Build file list for prompt
            file_list = "\n".join(
                [
                    f"- {f['filename']} (Ticket {f['ticket']}, Date: {f['date']})"
                    for f in uploaded_files
                ]
            )

            # Add message with all file attachments
            openai_client.beta.threads.messages.create(
                thread_id=thread.id,
                role="user",
                content=f"""Analyze these laboratory reports for longitudinal trends across multiple visits:

{file_list}

Provide a comprehensive trend analysis showing how lab values have changed over time, identifying improving, worsening, or stable trends.""",
                attachments=[
                    {"file_id": f["file_id"], "tools": [{"type": "file_search"}]}
                    for f in uploaded_files
                ],
            )

            # Run and wait for completion
            run = openai_client.beta.threads.runs.create_and_poll(
                thread_id=thread.id, assistant_id=assistant.id
            )

            if run.status == "completed":

                # Get analysis result
                messages = openai_client.beta.threads.messages.list(
                    thread_id=thread.id, order="desc", limit=1
                )

                analysis_text = ""
                for message in messages.data:
                    if message.role == "assistant":
                        for content_block in message.content:
                            if hasattr(content_block, "text"):
                                analysis_text += content_block.text.value

                # Cleanup assistant
                try:
                    openai_client.beta.assistants.delete(assistant.id)
                except Exception:
                    pass

                return analysis_text
            else:
                return f"Failed to analyze historical lab trends (status: {run.status})"

        except Exception as e:
            logger.error(f"Error in historical lab analysis: {e}")
            return f"Error analyzing historical lab trends: {str(e)}"

    def _analyze_assessment_type(
        self, assessment_type: str, assessment_data: List[Dict[str, Any]]
    ) -> str:
        """
        Analyze a specific assessment type across multiple tickets.

        Args:
            assessment_type: Type of assessment (vitals, cpet, xray, etc.)
            assessment_data: List of assessment data across tickets

        Returns:
            Analysis text for this assessment type
        """
        # Get system prompt from templates
        summary_store = get_summary_store()

        system_prompt = HISTORICAL_ASSESSMENT_ANALYSIS_PROMPT(assessment_type)
        if assessment_type == "lab_reports":

            # Collect all lab PDF documents from assessment_data
            all_lab_docs = []
            for item in assessment_data:
                ticket_num = item["ticket_number"]
                ticket_date = item.get("date", "Unknown")

                # item['data'] is a list of lab report documents
                for lab_doc in item.get("data", []):
                    all_lab_docs.append(
                        {
                            "ticket_number": ticket_num,
                            "date": ticket_date,
                            "content_ref": lab_doc.get("content_ref"),
                            "file_name": lab_doc.get("file_name", "lab_report.pdf"),
                        }
                    )

            # Analyze all lab PDFs for historical trends using OpenAI Assistants
            data_text = self._analyze_lab_reports_historical(all_lab_docs)

        else:
            # Format assessment data
            data_text = "\n\n".join(
                [
                    f"**Ticket {item['ticket_number']} ({item['date']})**\n{self._format_assessment_data(item['data'])}"
                    for item in assessment_data
                ]
            )

        user_prompt = f"""Analyze the following {assessment_type} data across {len(assessment_data)} visits:

{data_text}

Provide a concise longitudinal analysis."""

        try:
            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_prompt),
            ]

            response = self.llm.invoke(messages)
            return response.content

        except Exception as e:
            logger.error(f"Error analyzing {assessment_type}: {e}")
            return f"Unable to analyze {assessment_type} due to an error."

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

    def _extract_key_metrics(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Extract key health metrics from ticket data for comparison.

        Args:
            data: Raw ticket data

        Returns:
            Dictionary of key metrics
        """
        metrics = {
            "ticket_number": data.get("ticket_number"),
            "vitals": {},
            "cpet": {},
            "imaging": {},
            "assessments": {},
        }

        # Extract vital signs
        if data.get("vitals"):
            vitals = data["vitals"]
            metrics["vitals"] = {
                "weight": vitals.get("weight"),
                "bmi": vitals.get("bmi"),
                "body_fat": vitals.get("body_fat_percentage"),
                "systolic_bp": vitals.get("systolic_bp"),
                "diastolic_bp": vitals.get("diastolic_bp"),
                "heart_rate": vitals.get("heart_rate"),
                "vo2_max": vitals.get("vo2_max"),
            }

        # Extract CPET summary
        if data.get("cpet_summary"):
            cpet = data["cpet_summary"]
            metrics["cpet"] = {
                "interpretation": cpet.get("INTERPRETATION", {}).get("value"),
                "aerobic_fitness": cpet.get("AEROBIC FITNESS", {}).get("value"),
            }

        # Extract imaging findings
        if data.get("xray"):
            xray = data["xray"]
            metrics["imaging"]["xray"] = xray.get("findings")

        if data.get("ultrasound"):
            ultrasound = data["ultrasound"]
            if isinstance(ultrasound, dict) and ultrasound.get("ultrasound"):
                us_data = ultrasound["ultrasound"]
                metrics["imaging"]["ultrasound"] = {
                    "liver_findings": us_data.get("liver_findings"),
                    "visceral_fat": us_data.get("visceral_fat_thickness"),
                }

        return metrics

    def _generate_overall_analysis(
        self, assessment_analyses: List[Dict[str, Any]], latest_summary: str
    ) -> str:
        """
        Generate overall historical analysis from assessment-specific analyses.

        Args:
            assessment_analyses: List of individual assessment analyses
            latest_summary: Latest ticket summary

        Returns:
            Overall historical analysis text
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

LATEST VISIT SUMMARY:
{latest_summary}

Please provide an integrated overall historical analysis that synthesizes these findings into a cohesive clinical picture."""

        try:
            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_prompt),
            ]

            response = self.llm.invoke(messages)
            return response.content

        except Exception as e:
            logger.error(f"Error generating overall analysis: {e}")
            return "Unable to generate overall historical analysis due to an error."

    def _format_historical_data(self, historical_data: List[Dict[str, Any]]) -> str:
        """
        Format historical data for LLM consumption.

        Args:
            historical_data: List of historical ticket data

        Returns:
            Formatted string
        """
        if not historical_data:
            return "No historical data available."

        formatted = []

        for entry in reversed(historical_data):  # Show from oldest to newest
            ticket_num = entry.get("ticket_number")
            date = entry.get("date", "Unknown")
            data = entry.get("data", {})

            formatted.append(f"\n--- Ticket {ticket_num} ({date}) ---")

            # Vitals
            vitals = data.get("vitals", {})
            if vitals:
                formatted.append("\nVitals:")
                for key, value in vitals.items():
                    if value is not None:
                        formatted.append(
                            f"  - {key.replace('_', ' ').title()}: {value}"
                        )

            # CPET
            cpet = data.get("cpet", {})
            if cpet:
                formatted.append("\nCPET:")
                for key, value in cpet.items():
                    if value:
                        formatted.append(
                            f"  - {key.replace('_', ' ').title()}: {value}"
                        )

            # Imaging
            imaging = data.get("imaging", {})
            if imaging:
                formatted.append("\nImaging:")
                for key, value in imaging.items():
                    if value:
                        formatted.append(f"  - {key.upper()}: {value}")

        return "\n".join(formatted)


# Convenience function
def get_historical_analysis_service() -> HistoricalAnalysisService:
    """
    Get an instance of the HistoricalAnalysisService.

    Returns:
        HistoricalAnalysisService instance
    """
    return HistoricalAnalysisService()
