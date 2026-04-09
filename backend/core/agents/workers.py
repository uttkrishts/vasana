"""Worker agents for specialized assessment analysis."""

import asyncio
import json
import logging
import threading
from functools import partial
from typing import Any, Dict, List, Optional

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import tool

from backend.config.settings import settings
from backend.core.agents.models import AssessmentItem, WorkerBatchArgs
from backend.core.agents.summary_store import SummaryStore, get_summary_store
from backend.core.llm import get_llm
from backend.core.prompts import PROMPTS
from backend.core.services.pdf_extractor import extract_lab_report
from backend.core.utils.parallel import run_parallel

logger = logging.getLogger(__name__)


def _save_worker_results_bg(worker_type: str, results: list) -> None:
    """
    Fire-and-forget: persists worker results to the DB in a background daemon thread.
    Reads member_id / ticket_number from the SummaryStore run context set by the
    orchestrator before each run.
    """

    def _save():
        try:
            # Lazy import to avoid circular deps at module load time
            from backend.core.services.database_service import db_integration_service

            ctx = get_summary_store().get_run_context()
            if not ctx:
                logger.warning(
                    f"No run context found for {worker_type} — skipping DB save."
                )
                return

            db_integration_service.save_worker_analyses(
                member_id=ctx["member_id"],
                ticket_number=ctx["ticket_number"],
                worker_type=worker_type,
                results=results,
            )
        except Exception as e:
            logger.error(f"Background save failed for {worker_type}: {e}")

    t = threading.Thread(target=_save, daemon=True, name=f"db-save-{worker_type}")
    t.start()


def _extract_lab_doc_metadata(
    items: List[AssessmentItem],
    store: SummaryStore,
) -> List[Dict[str, Any]]:
    """Extract lab document metadata from assessment items.

    Resolves payload references and returns a flat list of
    ``{file_name, content_ref, file_path}`` dicts suitable for
    ``process_lab_documents``.
    """
    all_lab_docs: List[Dict[str, Any]] = []
    for item in items:
        try:
            resolved_payload = store.resolve(item.payload)
            lab_documents = (
                resolved_payload if isinstance(resolved_payload, list) else []
            )
            for doc in lab_documents:
                all_lab_docs.append(
                    {
                        "file_name": doc.get("file_name"),
                        "content_ref": doc.get("content_ref"),
                        "file_path": doc.get("file_path"),
                    }
                )
        except Exception as e:
            logger.error(
                f"Error extracting lab doc metadata for {item.assessment_name}: {e}"
            )
    return all_lab_docs


def run_worker_analysis_sync(
    model,
    prompt: str,
    item: AssessmentItem,
) -> Dict[str, Any]:
    """Synchronous version of worker analysis for parallel execution."""
    try:
        # Resolve payload reference if it's a store ref
        store = get_summary_store()
        resolved_payload = store.resolve(item.payload)
        print("🔍 PAYLOAD TYPE:", type(resolved_payload))
        print("🔍 PAYLOAD PREVIEW:", str(resolved_payload)[:300])
        messages = [
            SystemMessage(content=prompt),
            HumanMessage(
                content=f"Assessment Type: {item.assessment_type}\nAssessment Name: {item.assessment_name}\nPayload: {json.dumps(resolved_payload, ensure_ascii=False)}"
            ),
        ]

        response = model.invoke(messages)

        return {
            "assessment_type": item.assessment_type,
            "assessment_name": item.assessment_name,
            "output": response.content,
        }
    except Exception as e:
        logger.error(f"Error in worker analysis for {item.assessment_name}: {e}")
        return {
            "assessment_type": item.assessment_type,
            "assessment_name": item.assessment_name,
            "output": f"Error: {str(e)}",
            "error": str(e),
        }


def process_lab_documents(
    docs: List[Dict[str, Any]],
    prompt_instructions: str,
) -> Optional[Dict[str, Any]]:
    """
    Process lab report PDF documents by extracting text with PII redaction and sending
    the extracted content to LLM for analysis. Non-PDF files are skipped.

    Args:
        docs: List of lab report documents with metadata and content references
        prompt_instructions: Instructions to guide the LLM's analysis

    Returns:
        Analysis results with metadata or None if processing fails
    """

    logger.info("Starting lab document processing")
    store = get_summary_store()

    # Helper function to check if file is PDF
    def is_pdf(filename: str) -> bool:
        return filename.lower().endswith(".pdf")

    # 1. Extract text from PDF documents only
    logger.info(f"[Step 1/2] Extracting text from PDF documents...")
    extracted_docs = []

    for i, doc in enumerate(docs, 1):
        file_name = doc.get("file_name", "unknown")
        logger.info(f"Processing document {i}/{len(docs)}: {file_name}")

        # Skip non-PDF files
        if not is_pdf(file_name):
            logger.info(f"Skipping '{file_name}' — only PDF files are processed")
            continue

        try:
            content_ref = doc.get("content_ref")
            if not content_ref:
                logger.warning(f"⚠️ Skipping '{file_name}' — no content_ref provided")
                continue

            file_content = store.resolve(content_ref)
            if not file_content or not isinstance(file_content, bytes):
                logger.warning(
                    f"Skipping '{file_name}' — could not resolve file content"
                )
                continue

            logger.info(f"Extracting text from PDF with Docling...")

            # Extract and redact text from PDF
            extraction_result = extract_lab_report(file_content, filename=file_name)

            if not extraction_result.success:
                logger.error(
                    f"Failed to extract text from '{file_name}': {extraction_result.error}"
                )
                continue

            if not extraction_result.text.strip():
                logger.warning(f"Skipping '{file_name}' — no text extracted")
                continue

            logger.info(
                f"✅ Extracted {len(extraction_result.text)} chars from '{file_name}' "
                f"(redacted {len(extraction_result.redacted_items)} PII items)"
            )

            extracted_docs.append(
                {
                    "file_name": file_name,
                    "ticket_number": doc.get("ticket_number"),
                    "date": doc.get("date"),
                    "extracted_text": extraction_result.text,
                    "redacted_items_count": len(extraction_result.redacted_items),
                }
            )

        except Exception as e:
            logger.error(f"Failed to process '{file_name}': {e}")

    if not extracted_docs:
        logger.error("No PDF documents successfully processed for analysis.")
        return None

    logger.info(
        f"Summary: {len(extracted_docs)}/{len(docs)} PDF documents successfully extracted"
    )

    # 2. Build comprehensive prompt and analyze with LLM
    logger.info("[Step 2/2] Analyzing extracted content with LLM...")

    prefix = "**If the report contains patient age and/or gender, extract the details same as report.**\n\n"
    multiple = len(extracted_docs) > 1

    if multiple:
        logger.info(f"Mode: Multi-document analysis ({len(extracted_docs)} PDFs)")

        # Combine all extracted texts with clear separators
        combined_content = []
        for doc in extracted_docs:
            separator = f"\n{'='*80}\n"
            header = (
                f"DOCUMENT: {doc['file_name']}\n"
                f"TICKET: {doc['ticket_number']}\n"
                f"DATE: {doc['date']}\n"
                f"{'-'*80}\n"
            )
            combined_content.append(
                f"{separator}{header}{doc['extracted_text']}{separator}"
            )

        user_content = (
            f"{prefix}Below are {len(extracted_docs)} lab reports. "
            f"Analyze the historical trends and provide a clear longitudinal clinical summary.\n"
            f"{''.join(combined_content)}"
        )
    else:
        logger.info(
            f"Mode: Single-document analysis — {extracted_docs[0]['file_name']}"
        )
        doc = extracted_docs[0]
        user_content = (
            f"{prefix}Below is a lab report. Provide a clear clinical interpretation.\n\n"
            f"DOCUMENT: {doc['file_name']}\n"
            f"TICKET: {doc['ticket_number']}\n"
            f"DATE: {doc['date']}\n"
            f"{'-'*80}\n"
            f"{doc['extracted_text']}"
        )

    # Get LLM and analyze
    model = get_llm("worker", temperature=0.3)

    messages = [
        SystemMessage(content=prompt_instructions),
        HumanMessage(content=user_content),
    ]

    async def generate():
        try:
            response = await model.ainvoke(messages)
            logger.info("Lab document analysis completed successfully")

            return {
                "assessment_type": "Labs",
                "assessment_name": "Lab Reports",
                "output": response.content,
            }
        except Exception as e:
            logger.error(f"LLM analysis failed: {e}", exc_info=True)
            return None

    return asyncio.run(generate())


def is_pdf(filename: str) -> bool:
    return filename.lower().endswith(".pdf")


def extract_single_lab_doc(doc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Retrieves raw PDF from summary store, extracts text, stores text, returns metadata.
    """
    # Helper function to check if file is PDF
    store = get_summary_store()

    file_name = doc.get("file_name", "document.pdf")
    if not is_pdf(file_name):
        logger.info(f"Skipping '{file_name}' — only PDF files are processed")
        return None

    try:
        content_ref = doc.get("content_ref")

        if not content_ref:
            return None

        # 1. Retrieve the raw PDF bytes that fetch_documents already stored
        pdf_bytes = store.resolve(content_ref)
        if not pdf_bytes:
            logger.error(
                f"[lab_docs] Could not get bytes from store for: {content_ref}"
            )
            return None

        # 2. Extract text (using your Docling/OCR logic)
        extraction_result = extract_lab_report(pdf_bytes=pdf_bytes, filename=file_name)

        if not extraction_result.success:
            return None

        # 3. Store the EXTRACTED TEXT in summary store
        text_ref = store.store(
            extraction_result.text,
            prefix=f"lab_extracted_{file_name.replace('.pdf', '')}",
        )

        # 4. Return the new reference for the worker
        return {
            "file_name": file_name,
            "content_ref": text_ref,  # This points to the text now
            "content_type": "text/plain",
            "file_path": doc.get("file_path"),
            "extraction_metadata": extraction_result.metadata,
        }
    except Exception as e:
        logger.error(f"Error in parallel extraction: {e}")
        return None


async def run_worker_analysis(
    model,
    prompt: str,
    item: AssessmentItem,
) -> Dict[str, Any]:
    """Run a single worker analysis."""
    # Resolve payload reference if it's a store ref
    store = get_summary_store()
    resolved_payload = store.resolve(item.payload)

    if isinstance(resolved_payload, (dict, list)):
        user_content = json.dumps(resolved_payload, ensure_ascii=False)
    else:
        user_content = str(resolved_payload)

    messages = [SystemMessage(content=prompt), HumanMessage(content=user_content)]
    response = await model.ainvoke(messages)

    return {
        "assessment_type": item.assessment_type,
        "assessment_name": item.assessment_name,
        "output": response.content,
    }


def create_worker_tool(worker_type: str) -> Any:
    """Create a worker tool for a specific type."""
    worker_model = get_llm("worker")

    prompt_map = {
        "wellness": PROMPTS["wellness_worker"],
        "behavior": PROMPTS["behavior_worker"],
        "physical": PROMPTS["physical_worker"],
        "lab": PROMPTS["lab_report_worker"],
    }

    description_map = {
        "wellness": "Assign wellness assessments to wellness specialist.",
        "behavior": "Assign behavioral assessments to behavior specialist.",
        "physical": "Assign physical assessments to physical specialist.",
        "lab": "Assign lab report assessments to lab specialist.",
    }

    @tool(
        f"{worker_type}_worker",
        description=description_map.get(worker_type, f"{worker_type} specialist"),
        args_schema=WorkerBatchArgs,
        return_direct=False,
    )
    def worker_tool(items: List[AssessmentItem]) -> str:
        """Process assessment items for this worker type."""
        store = get_summary_store()

        async def process():
            filtered = [it for it in items if it.assessment_type.lower() == worker_type]
            if not filtered:
                return json.dumps([])

            semaphore = asyncio.Semaphore(settings.openai.worker_max_concurrency)

            async def guarded_run(item: AssessmentItem):
                async with semaphore:
                    return await run_worker_analysis(
                        worker_model, prompt_map[worker_type], item
                    )

            results = await asyncio.gather(*[guarded_run(it) for it in filtered])

            # 🔖 Persist results to DB immediately in a background thread
            _save_worker_results_bg(worker_type, list(results))

            # Store results in summary store and return reference
            ref_id = store.store(results, prefix=f"{worker_type}_report")
            return ref_id

        return asyncio.run(process())

    return worker_tool


def create_lab_report_worker() -> Any:
    """Create a lab report analysis worker that processes PDF content directly."""

    @tool(
        "labs_worker",
        description="Assign lab report assessments to lab specialist.",
        args_schema=WorkerBatchArgs,
        return_direct=False,
    )
    def lab_report_tool(items: List[AssessmentItem]) -> str:
        """Process lab report assessment items and return physician analysis."""
        store = get_summary_store()

        # Filter for lab assessments only
        filtered = [it for it in items if it.assessment_type.lower() == "labs"]
        if not filtered:
            return json.dumps([])

        results = []

        # Collect all documents from all items using shared helper
        all_lab_docs = _extract_lab_doc_metadata(filtered, store)

        # Process all lab documents in parallel
        if all_lab_docs:
            logger.info(f"Processing {len(all_lab_docs)} lab documents in parallel...")

            worker_fn = partial(
                process_lab_documents,
                prompt_instructions=PROMPTS["lab_report_worker"],
            )

            # doc_groups = [[doc] for doc in all_lab_docs]

            parallel_results = run_parallel(
                worker_fn,
                all_lab_docs,
                max_workers=min(
                    3, len(all_lab_docs)
                ),  # Limit to 3 concurrent LLM calls
            )

            # Filter out None results and add to results
            results.extend([r for r in parallel_results if r is not None])

        # 🔖 Persist results to DB immediately in a background thread
        if results:
            _save_worker_results_bg("labs", results)

        # Store results in summary store and return reference
        if results:
            ref_id = store.store(results, prefix="labs_report")
            return ref_id

        return json.dumps([])

    return lab_report_tool


def create_plan_expert_tool() -> Any:
    """Create the plan expert tool for final summary generation."""

    @tool(
        "plan_expert",
        description="Generate comprehensive clinical summary from specialist reports. Accepts either raw reports or reference IDs (can be comma-separated for multiple refs).",
        return_direct=False,
    )
    def plan_expert_tool(assessment_reports: str) -> str:
        """Generate final clinical summary."""
        store = get_summary_store()

        # Check if we have multiple comma-separated references
        if "," in assessment_reports and all(
            store.is_reference(ref.strip()) for ref in assessment_reports.split(",")
        ):
            # Multiple references - resolve each and combine
            resolved_reports = []
            for ref in assessment_reports.split(","):
                ref = ref.strip()
                resolved_data = store.resolve(ref)
                if resolved_data:
                    # If it's a list, extend; if it's a dict, append
                    if isinstance(resolved_data, list):
                        resolved_reports.extend(resolved_data)
                    else:
                        resolved_reports.append(resolved_data)
        elif store.is_reference(assessment_reports):
            # Single reference
            resolved_reports = store.resolve(assessment_reports)
        else:
            # Handle backwards compatibility - try to parse as JSON
            try:
                resolved_reports = (
                    json.loads(assessment_reports)
                    if isinstance(assessment_reports, str)
                    else assessment_reports
                )
            except (json.JSONDecodeError, TypeError):
                resolved_reports = assessment_reports

        model = get_llm("worker", temperature=0.3)

        messages = [
            SystemMessage(content=PROMPTS["plan_expert"]),
            HumanMessage(content=json.dumps(resolved_reports, ensure_ascii=False)),
        ]

        async def generate():
            response = await model.ainvoke(messages)
            # Store the clinical summary and return reference
            ref_id = store.store(response.content, prefix="clinical_summary")
            return ref_id

        return asyncio.run(generate())

    return plan_expert_tool


def create_nutrition_expert_tool() -> Any:
    """Create the nutrition expert tool to generate nutrition recommendations based on clinical summary."""

    @tool(
        "nutrition_expert",
        description="Generate nutrition recommendations based on the clinical summary. Accepts either raw summary or reference ID. Returns only the nutrition recommendations section.",
        return_direct=False,
    )
    def nutrition_expert_tool(clinical_summary: str) -> str:
        """Generate nutrition recommendations based on clinical summary."""
        store = get_summary_store()

        # Resolve reference if provided
        resolved_summary = store.resolve(clinical_summary)

        model = get_llm("worker", temperature=0.3)

        messages = [
            SystemMessage(content=PROMPTS["nutrition_expert"]),
            HumanMessage(content=str(resolved_summary)),
        ]

        async def generate():
            response = await model.ainvoke(messages)
            # Store nutrition recommendations and return reference
            ref_id = store.store(response.content, prefix="nutrition_recommendations")
            return ref_id

        return asyncio.run(generate())

    return nutrition_expert_tool


def create_parallel_batch_worker() -> Any:
    """
    Create a parallel batch worker that processes all assessments concurrently.
    This significantly speeds up summary generation for single tickets.
    """
    worker_model = get_llm("worker")

    @tool(args_schema=WorkerBatchArgs)
    def parallel_assessment_batch_worker(items: List[AssessmentItem]) -> str:
        """
        Process ALL assessment types in parallel for maximum speed.
        This tool analyzes wellness, behavior, physical assessments, and lab reports concurrently.
        Use this for fast, comprehensive analysis of all patient data.

        Args:
            items: List of assessment items to process in parallel

        Returns:
            Reference ID to the analysis results
        """
        store = get_summary_store()

        # Separate lab reports from other assessments
        lab_items = [item for item in items if item.assessment_type.lower() == "lab"]
        other_items = [item for item in items if item.assessment_type.lower() != "lab"]

        logger.info(
            f"🚀 Processing {len(other_items)} assessments + {len(lab_items)} lab reports in parallel"
        )

        # Process non-lab assessments in parallel
        # (payload refs are resolved inside run_worker_analysis_sync)
        def process_assessment(item):
            """Process a single non-lab assessment."""
            prompt_key = (
                "lab_report_worker"
                if item.assessment_type.lower() == "lab"
                else f"{item.assessment_type.lower()}_worker"
            )
            prompt = PROMPTS.get(prompt_key, PROMPTS.get("wellness_worker"))
            return run_worker_analysis_sync(worker_model, prompt, item)

        results = []
        tasks = []

        # Run all non-lab assessments in parallel
        if other_items:
            tasks.append(
                lambda: run_parallel(
                    process_assessment,
                    other_items,
                    max_workers=min(6, len(other_items)),
                )
            )
        if lab_items:
            tasks.append(
                lambda: run_parallel(
                    process_assessment,
                    lab_items,
                    max_workers=min(2, len(lab_items)),
                )
            )
        if tasks:
            outer_results = run_parallel(lambda fn: fn(), tasks, max_workers=len(tasks))
            for r in outer_results:
                if isinstance(r, list):
                    results.extend(
                        [x for x in r if not isinstance(x, Exception) and x is not None]
                    )
        logger.info(
            f"✅ Parallel processing complete: {len(results)} assessments analyzed"
        )

        # 🔖 Persist results to DB immediately in a background thread
        if results:
            _save_worker_results_bg("parallel_batch", results)

        # Store in summary store
        if results:
            ref_id = store.store(results, prefix="parallel_batch")
            return ref_id

        return json.dumps([])

    return parallel_assessment_batch_worker


def create_retrieve_content_tool() -> Any:
    """Create a tool to retrieve content from a reference ID."""

    @tool(
        "retrieve_content",
        description="Retrieve the actual content from a reference ID. Use this to get the full content of clinical summaries or nutrition recommendations when you need to output the final merged document.",
        return_direct=False,
    )
    def retrieve_content_tool(reference_id: str) -> str:
        """Retrieve content from a reference ID."""
        store = get_summary_store()

        # Resolve the reference
        content = store.resolve(reference_id)

        if content is None or content == reference_id:
            return f"Error: Could not find content for reference {reference_id}"

        return str(content)

    return retrieve_content_tool
