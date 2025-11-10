"""Worker agents for specialized assessment analysis."""

import json
import asyncio
import io
import logging
from typing import Any, Dict, List
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_core.tools import tool
from openai import OpenAI
from backend.config.settings import settings
from backend.core.agents.models import AssessmentItem, WorkerBatchArgs
from backend.core.prompts import PROMPTS
from backend.core.agents.summary_store import get_summary_store
from backend.core.utils.parallel import run_parallel

logger = logging.getLogger(__name__)


def run_worker_analysis_sync(
    model: ChatOpenAI,
    prompt: str,
    item: AssessmentItem,
) -> Dict[str, Any]:
    """Synchronous version of worker analysis for parallel execution."""
    try:
        messages = [
            SystemMessage(content=prompt),
            HumanMessage(content=f"Assessment Type: {item.assessment_type}\nAssessment Name: {item.assessment_name}\nPayload: {json.dumps(item.payload, ensure_ascii=False)}")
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
            "error": str(e)
        }


async def run_worker_analysis(
    model: ChatOpenAI,
    prompt: str,
    item: AssessmentItem,
) -> Dict[str, Any]:
    """Run a single worker analysis."""
    if isinstance(item.payload, (dict, list)):
        user_content = json.dumps(item.payload, ensure_ascii=False)
    else:
        user_content = str(item.payload)
    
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
        max_retries=settings.openai.max_retries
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
                        worker_model, 
                        prompt_map[worker_type], 
                        item
                    )
            
            results = await asyncio.gather(*[guarded_run(it) for it in filtered])
            
            # Store results in summary store and return reference
            ref_id = store.store(results, prefix=f"{worker_type}_report")
            return ref_id
        
        return asyncio.run(process())
    
    return worker_tool


def create_lab_report_worker() -> Any:
    """Create a lab report analysis worker that uses OpenAI file upload."""
    openai_client = OpenAI(api_key=settings.openai.api_key)
    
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
        
        # Process all lab documents in parallel
        def process_single_lab_document(doc_info):
            """Process a single lab document."""
            doc, openai_client_local, store_local = doc_info
            
            try:
                # Get PDF content from content_ref
                content_ref = doc.get('content_ref')
                if not content_ref:
                    logger.warning(f"No content_ref for document: {doc.get('file_name')}")
                    return None
                
                pdf_content = store_local.resolve(content_ref)
                if not pdf_content or not isinstance(pdf_content, bytes):
                    logger.warning(f"Could not resolve PDF content for ref: {content_ref}")
                    return None
                
                # Upload PDF to OpenAI for analysis
                filename = doc.get('file_name', 'lab_report.pdf')
                logger.info(f"Uploading lab report to OpenAI: {filename}")
                
                pdf_file = io.BytesIO(pdf_content)
                pdf_file.name = filename
                
                # Upload file for assistants
                file_response = openai_client_local.files.create(
                    file=pdf_file,
                    purpose='assistants'
                )
                file_id = file_response.id
                logger.info(f"Uploaded to OpenAI with file ID: {file_id}")
                
                # Use Assistants API v2 (current approach)
                try:
                    # Create assistant with file_search tool
                    assistant = openai_client_local.beta.assistants.create(
                        name="Lab Report Physician Reviewer",
                        instructions=PROMPTS["lab_report_worker"],
                        model="gpt-4.1",
                        tools=[{"type": "file_search"}],
                        temperature=settings.openai.temperature_worker
                    )
                    
                    # Create thread
                    thread = openai_client_local.beta.threads.create()
                    
                    # Add message with file attachment
                    openai_client_local.beta.threads.messages.create(
                        thread_id=thread.id,
                        role="user",
                        content=f"Please review the laboratory report in file {filename} and provide your clinical interpretation as the attending physician.",
                        attachments=[
                            {
                                "file_id": file_id,
                                "tools": [{"type": "file_search"}]
                            }
                        ]
                    )
                    
                    # Run and wait for completion
                    run = openai_client_local.beta.threads.runs.create_and_poll(
                        thread_id=thread.id,
                        assistant_id=assistant.id
                    )
                    
                    # Check run status
                    if run.status != 'completed':
                        raise Exception(f"Run failed with status: {run.status}")
                    
                    # Get messages
                    messages = openai_client_local.beta.threads.messages.list(
                        thread_id=thread.id,
                        order="desc",
                        limit=1
                    )
                    
                    # Extract analysis from response
                    print(messages.data)
                    analysis_text = ""
                    for message in messages.data:
                        if message.role == "assistant":
                            for content_block in message.content:
                                if hasattr(content_block, 'text'):
                                    analysis_text += content_block.text.value
                            break
                    
                    result = {
                        "assessment_type": "labs",
                        "assessment_name": filename,
                        "output": analysis_text,
                        "file_id": file_id,
                        "assistant_id": assistant.id,
                        "thread_id": thread.id,
                    }
                    
                    logger.info(f"Successfully analyzed lab report: {filename}")
                    
                    # Cleanup (optional - assistants can be reused or deleted)
                    try:
                        openai_client_local.beta.assistants.delete(assistant.id)
                    except Exception:
                        pass  # Ignore cleanup errors
                    
                    return result
                    
                except Exception as analysis_error:
                    logger.error(f"Error during analysis: {str(analysis_error)}")
                    return {
                        "assessment_type": "labs",
                        "assessment_name": filename,
                        "output": f"Error analyzing lab report: {str(analysis_error)}",
                        "error": str(analysis_error)
                    }
                    
            except Exception as doc_error:
                logger.error(f"Error processing lab document {doc.get('file_name')}: {str(doc_error)}")
                return {
                    "assessment_type": "labs",
                    "assessment_name": doc.get('file_name', 'unknown'),
                    "output": f"Error analyzing lab report: {str(doc_error)}",
                    "error": str(doc_error)
                }
        
        # Collect all documents from all items
        all_lab_docs = []
        for item in filtered:
            try:
                # Get lab documents from payload
                lab_documents = item.payload if isinstance(item.payload, list) else []
                # Add document info with clients (only metadata, not binary content)
                for doc in lab_documents:
                    # Filter out any binary content fields, keep only metadata
                    doc_metadata = {
                        'file_name': doc.get('file_name'),
                        'content_ref': doc.get('content_ref'),
                        'file_path': doc.get('file_path')
                    }
                    all_lab_docs.append((doc_metadata, openai_client, store))
                        
            except Exception as e:
                logger.error(f"Error processing lab assessment {item.assessment_name}: {str(e)}")
                results.append({
                    "assessment_type": "labs",
                    "assessment_name": item.assessment_name,
                    "output": f"Error processing lab assessment: {str(e)}",
                    "error": str(e)
                })
        
        # Process all lab documents in parallel
        if all_lab_docs:
            logger.info(f"Processing {len(all_lab_docs)} lab documents in parallel...")
            parallel_results = run_parallel(
                process_single_lab_document,
                all_lab_docs,
                max_workers=min(3, len(all_lab_docs))  # Limit to 3 concurrent OpenAI API calls
            )
            
            # Filter out None results and add to results
            results.extend([r for r in parallel_results if r is not None])
        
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
        if "," in assessment_reports and all(store.is_reference(ref.strip()) for ref in assessment_reports.split(",")):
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
                resolved_reports = json.loads(assessment_reports) if isinstance(assessment_reports, str) else assessment_reports
            except (json.JSONDecodeError, TypeError):
                resolved_reports = assessment_reports
        
        model = ChatOpenAI(
            api_key=settings.openai.api_key,
            model=settings.openai.model_worker, 
            temperature=0.3,
            timeout=settings.openai.timeout,
            max_retries=settings.openai.max_retries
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
            max_retries=settings.openai.max_retries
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
        max_retries=settings.openai.max_retries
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
        
        logger.info(f"🚀 Processing {len(other_items)} assessments + {len(lab_items)} lab reports in parallel")
        
        # Process non-lab assessments in parallel
        def process_assessment(item):
            """Process a single non-lab assessment."""
            prompt_key = f"{item.assessment_type.lower()}_worker"
            prompt = PROMPTS.get(prompt_key, PROMPTS.get("wellness_worker"))
            return run_worker_analysis_sync(worker_model, prompt, item)
        
        results = []
        
        # Run all non-lab assessments in parallel
        if other_items:
            logger.info(f"Processing {len(other_items)} standard assessments concurrently...")
            parallel_results = run_parallel(
                process_assessment,
                other_items,
                max_workers=min(6, len(other_items))  # Max 6 concurrent LLM calls
            )
            results.extend([r for r in parallel_results if not isinstance(r, Exception)])
        
        # Process lab reports in parallel (already implemented)
        if lab_items:
            logger.info(f"Processing {len(lab_items)} lab reports...")
            # Get lab documents from payload
            all_lab_docs = []
            for item in lab_items:
                lab_documents = item.payload if isinstance(item.payload, list) else []
                for doc in lab_documents:
                    # Only pass metadata, not binary content (content is retrieved via content_ref)
                    doc_metadata = {
                        'file_name': doc.get('file_name'),
                        'content_ref': doc.get('content_ref'),
                        'file_path': doc.get('file_path')
                    }
                    all_lab_docs.append((doc_metadata, OpenAI(api_key=settings.openai.api_key), store))
            
            if all_lab_docs:
                def process_single_lab_document(doc_info):
                    """Process a single lab document."""
                    doc, openai_client_local, store_local = doc_info
                    
                    try:
                        content_ref = doc.get('content_ref')
                        if not content_ref:
                            return None
                        
                        pdf_content = store_local.resolve(content_ref)
                        if not pdf_content or not isinstance(pdf_content, bytes):
                            return None
                        
                        filename = doc.get('file_name', 'lab_report.pdf')
                        logger.info(f"Uploading lab report to OpenAI: {filename}")
                        
                        pdf_file = io.BytesIO(pdf_content)
                        pdf_file.name = filename
                        
                        file_response = openai_client_local.files.create(
                            file=pdf_file,
                            purpose='assistants'
                        )
                        file_id = file_response.id
                        
                        try:
                            assistant = openai_client_local.beta.assistants.create(
                                name="Lab Report Physician Reviewer",
                                instructions=PROMPTS["lab_report_worker"],
                                model="gpt-4.1",
                                tools=[{"type": "file_search"}],
                                temperature=settings.openai.temperature_worker
                            )
                            
                            thread = openai_client_local.beta.threads.create()
                            
                            openai_client_local.beta.threads.messages.create(
                                thread_id=thread.id,
                                role="user",
                                content=f"Please review the laboratory report in file {filename} and provide your clinical interpretation as the attending physician.",
                                attachments=[{"file_id": file_id, "tools": [{"type": "file_search"}]}]
                            )
                            
                            run = openai_client_local.beta.threads.runs.create_and_poll(
                                thread_id=thread.id,
                                assistant_id=assistant.id
                            )
                            
                            if run.status != 'completed':
                                raise Exception(f"Run failed with status: {run.status}")
                            
                            messages = openai_client_local.beta.threads.messages.list(
                                thread_id=thread.id,
                                order="desc",
                                limit=1
                            )
                            
                            analysis_text = ""
                            for message in messages.data:
                                if message.role == "assistant":
                                    for content_block in message.content:
                                        if hasattr(content_block, 'text'):
                                            analysis_text += content_block.text.value
                                    break
                            
                            try:
                                openai_client_local.beta.assistants.delete(assistant.id)
                            except Exception:
                                pass
                            
                            return {
                                "assessment_type": "labs",
                                "assessment_name": filename,
                                "output": analysis_text,
                            }
                        except Exception as analysis_error:
                            logger.error(f"Error analyzing {filename}: {analysis_error}")
                            return {
                                "assessment_type": "labs",
                                "assessment_name": filename,
                                "output": f"Error: {str(analysis_error)}",
                                "error": str(analysis_error)
                            }
                    except Exception:
                        return None
                
                lab_results = run_parallel(
                    process_single_lab_document,
                    all_lab_docs,
                    max_workers=min(3, len(all_lab_docs))
                )
                results.extend([r for r in lab_results if r is not None])
        
        logger.info(f"✅ Parallel processing complete: {len(results)} assessments analyzed")
        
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
