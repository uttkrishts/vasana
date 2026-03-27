"""Worker agents for specialized assessment analysis."""

import asyncio
import hashlib
import json
import logging
import threading
from functools import partial
from typing import Any, Dict, List

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from openai import OpenAI

from backend.config.settings import settings
from backend.core.agents.models import AssessmentItem, WorkerBatchArgs
from backend.core.agents.summary_store import get_summary_store
from backend.core.prompts import PROMPTS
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


def run_worker_analysis_sync(
    model: ChatOpenAI,
    prompt: str,
    item: AssessmentItem,
) -> Dict[str, Any]:
    """Synchronous version of worker analysis for parallel execution."""
    try:
        # Resolve payload reference if it's a store ref
        store = get_summary_store()
        resolved_payload = store.resolve(item.payload)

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


def _generate_doc_hash(doc: dict) -> str:
    """
    Generate a short hash for a document based on its metadata for deduplication.
    Uses file_name, ticket_number, and date to create a unique identifier.
    """
    raw = (
        f"{doc.get('file_name','')}|{doc.get('ticket_number','')}|{doc.get('date','')}"
    )
    return hashlib.sha256(raw.encode()).hexdigest()[:12]


def process_lab_documents(
    docs: List[Dict[str, Any]],
    prompt_instructions: str,
    openai_model: str = "gpt-4.1",
    temperature: float = 0.2,
    return_metadata: bool = True,
):
    """
    Process lab report documents by uploading to OpenAI, creating an assistant, and extracting insights.
    Args:
        docs: List of lab report documents with metadata and content references
        prompt_instructions: Instructions to guide the assistant's analysis
        openai_model: OpenAI model to use for analysis
        temperature: Temperature setting for the assistant
        return_metadata: Whether to include file metadata in the output (for debugging)
    Returns:
        Analysis results with optional metadata
    """
    import io

    logger.info("Starting lab document processing")
    store = get_summary_store()
    client = OpenAI(api_key=settings.openai.api_key)

    # Build a lookup of already-uploaded files (hash → file_id)
    logger.info("[Step 1/4] Checking existing OpenAI files for reuse...")
    existing_files = {f.filename: f.id for f in client.files.list().data}
    logger.info(f"Found {len(existing_files)} existing file(s) in OpenAI")

    # 2. Upload or reuse PDFs
    logger.info(f"[Step 2/4] Preparing {len(docs)} PDF file(s)...")
    uploads = []
    for i, doc in enumerate(docs, 1):
        file_name = doc.get("file_name", "unknown")
        logger.info(f"Processing document {i}/{len(docs)}: {file_name}")

        try:
            content_ref = doc.get("content_ref")
            if not content_ref:
                logger.warning(f"⚠️ Skipping '{file_name}' — no content_ref provided")
                continue

            pdf_content = store.resolve(content_ref)
            if not pdf_content or not isinstance(pdf_content, bytes):
                logger.warning(
                    f"⚠️ Skipping '{file_name}' — could not resolve PDF content"
                )
                continue

            short_hash = _generate_doc_hash(doc)
            hashed_name = f"{short_hash}__{file_name}"

            # Check if already uploaded
            if hashed_name in existing_files:
                file_id = existing_files[hashed_name]
                logger.info(f"♻️ Reusing existing file '{hashed_name}' — {file_id}")
            else:
                pdf_file = io.BytesIO(pdf_content)
                pdf_file.name = hashed_name

                file_id = client.files.create(file=pdf_file, purpose="assistants").id
                logger.info(
                    f"⬆️ Uploaded '{hashed_name}' ({len(pdf_content)} bytes) — {file_id}"
                )

            uploads.append(
                {
                    "file_id": file_id,
                    "filename": file_name,
                    "ticket": doc.get("ticket_number"),
                    "date": doc.get("date"),
                }
            )
        except Exception as e:
            logger.error(f"❌ Failed to process '{file_name}': {e}")

    logger.info(f"Summary: {len(uploads)}/{len(docs)} files ready")

    if not uploads:
        logger.error("No documents available for analysis.")
        return "No documents available for analysis."

    # 3. Build user prompt
    logger.info("[Step 3/4] Building user prompt...")
    prefix = "**If the report contains patient age and/or gender, extract the details same as report.**\n\n"
    multiple = len(uploads) > 1

    if multiple:
        logger.info(f"  Mode: Multi-document ({len(uploads)} files)")
        file_list = "\n".join(
            f"- {u['filename']} (Ticket {u['ticket']}, Date: {u['date']})"
            for u in uploads
        )
        user_prompt = (
            f"{prefix}Use the available lab reports to analyze historical trends:\n\n"
            f"{file_list}\n\nProvide a clear longitudinal clinical summary."
        )
    else:
        logger.info(f"  Mode: Single-document — {uploads[0]['filename']}")
        user_prompt = (
            f"{prefix}Use the available lab report {uploads[0]['filename']} "
            f"and provide a clear clinical interpretation."
        )

    # 4. Create assistant, attach files to message & run
    logger.info("[Step 4/4] Creating assistant and running analysis...")
    assistant = client.beta.assistants.create(
        name="Lab Report Processor",
        instructions=prompt_instructions,
        model=openai_model,
        tools=[{"type": "file_search"}],
        temperature=temperature,
    )

    try:
        thread = client.beta.threads.create()

        # Attach files directly — no persistent vector store needed
        attachments = [
            {"file_id": u["file_id"], "tools": [{"type": "file_search"}]}
            for u in uploads
        ]

        client.beta.threads.messages.create(
            thread_id=thread.id,
            role="user",
            content=user_prompt,
            attachments=attachments,
        )
        logger.info(f"  ✅ Message sent with {len(attachments)} attachment(s)")

        run = client.beta.threads.runs.create_and_poll(
            thread_id=thread.id, assistant_id=assistant.id
        )

        if run.status != "completed":
            logger.error(f"  ❌ Run failed: {run.status}")
            return f"Run failed: {run.status}"

        # Extract result
        logger.info("  Extracting response...")
        messages = client.beta.threads.messages.list(
            thread_id=thread.id, order="desc", limit=1
        )
        output = "".join(
            block.text.value
            for msg in messages.data
            if msg.role == "assistant"
            for block in msg.content
            if hasattr(block, "text")
        )

    except Exception as e:
        logger.error(f"  ❌ Assistant run failed: {e}")
        return "Run execution failed."
    finally:
        try:
            client.beta.assistants.delete(assistant.id)
            logger.info(f"  🗑️ Assistant cleaned up")
        except Exception:
            logger.warning(f"  ⚠️ Failed to delete assistant {assistant.id}")

    logger.info("✅ Lab document processing completed")

    return {
        "assessment_type": "Labs",
        "assessment_name": "Lab Reports",
        "output": output,
    }


async def run_worker_analysis(
    model: ChatOpenAI,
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
    worker_model = ChatOpenAI(
        api_key=settings.openai.api_key,
        model=settings.openai.model_worker,
        temperature=settings.openai.temperature_worker,
        timeout=settings.openai.timeout,
        max_retries=settings.openai.max_retries,
    )

    prompt_map = {
        "wellness": PROMPTS["wellness_worker"],
        "behavior": PROMPTS["behavior_worker"],
        "physical": PROMPTS["physical_worker"],
    }

    description_map = {
        "wellness": "Assign wellness assessments to wellness specialist.",
        "behavior": "Assign behavioral assessments to behavior specialist.",
        "physical": "Assign physical assessments to physical specialist.",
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
    """Create a lab report analysis worker that uses OpenAI file upload."""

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

        # Collect all documents from all items
        all_lab_docs = []
        for item in filtered:
            try:
                # Resolve payload reference if it's a store ref
                resolved_payload = store.resolve(item.payload)
                # Get lab documents from payload
                lab_documents = (
                    resolved_payload if isinstance(resolved_payload, list) else []
                )
                # Add document info with clients (only metadata, not binary content)
                for doc in lab_documents:
                    # Filter out any binary content fields, keep only metadata
                    doc_metadata = {
                        "file_name": doc.get("file_name"),
                        "content_ref": doc.get("content_ref"),
                        "file_path": doc.get("file_path"),
                    }
                    all_lab_docs.append(doc_metadata)

            except Exception as e:
                logger.error(
                    f"Error processing lab assessment {item.assessment_name}: {str(e)}"
                )
                results.append(
                    {
                        "assessment_type": "labs",
                        "assessment_name": item.assessment_name,
                        "output": f"Error processing lab assessment: {str(e)}",
                        "error": str(e),
                    }
                )

        # Process all lab documents in parallel
        if all_lab_docs:
            logger.info(f"Processing {len(all_lab_docs)} lab documents in parallel...")

            worker_fn = partial(
                process_lab_documents,
                prompt_instructions=PROMPTS["lab_report_worker"],
                openai_model="gpt-4.1",
                temperature=settings.openai.temperature_worker,
                return_metadata=True,
            )

            parallel_results = run_parallel(
                worker_fn,
                all_lab_docs,
                max_workers=min(
                    3, len(all_lab_docs)
                ),  # Limit to 3 concurrent OpenAI API calls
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

        model = ChatOpenAI(
            api_key=settings.openai.api_key,
            model=settings.openai.model_worker,
            temperature=0.3,
            timeout=settings.openai.timeout,
            max_retries=settings.openai.max_retries,
        )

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

        model = ChatOpenAI(
            api_key=settings.openai.api_key,
            model=settings.openai.model_worker,
            temperature=0.3,
            timeout=settings.openai.timeout,
            max_retries=settings.openai.max_retries,
        )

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
    worker_model = ChatOpenAI(
        api_key=settings.openai.api_key,
        model=settings.openai.model_worker,
        temperature=settings.openai.temperature_worker,
        timeout=settings.openai.timeout,
        max_retries=settings.openai.max_retries,
    )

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
        lab_items = [item for item in items if item.assessment_type.lower() == "labs"]
        other_items = [item for item in items if item.assessment_type.lower() != "labs"]

        logger.info(
            f"🚀 Processing {len(other_items)} assessments + {len(lab_items)} lab reports in parallel"
        )

        # Process non-lab assessments in parallel
        # (payload refs are resolved inside run_worker_analysis_sync)
        def process_assessment(item):
            """Process a single non-lab assessment."""
            prompt_key = f"{item.assessment_type.lower()}_worker"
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

        # Process lab reports in parallel (already implemented)
        if lab_items:
            logger.info(f"Processing {len(lab_items)} lab reports...")
            # Get lab documents from payload (resolve refs first)
            all_lab_docs = []
            for item in lab_items:
                resolved_payload = store.resolve(item.payload)
                lab_documents = (
                    resolved_payload if isinstance(resolved_payload, list) else []
                )
                for doc in lab_documents:
                    # Only pass metadata, not binary content (content is retrieved via content_ref)
                    doc_metadata = {
                        "file_name": doc.get("file_name"),
                        "content_ref": doc.get("content_ref"),
                        "file_path": doc.get("file_path"),
                    }
                    all_lab_docs.append(doc_metadata)

            if all_lab_docs:

                worker_fn = partial(
                    process_lab_documents,
                    prompt_instructions=PROMPTS["lab_report_worker"],
                    return_metadata=False,
                )
                tasks.append(
                    lambda: run_parallel(
                        worker_fn,
                        [all_lab_docs],
                        max_workers=min(3, len(all_lab_docs)),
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
