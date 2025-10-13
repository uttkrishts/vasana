"""Worker agents for specialized assessment analysis."""

import json
import asyncio
from typing import Any, Dict, List
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_core.tools import tool
from backend.config.settings import settings
from backend.core.agents.models import AssessmentItem, WorkerBatchArgs
from backend.core.prompts import PROMPTS
from backend.core.agents.summary_store import get_summary_store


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
        temperature=settings.openai.temperature_worker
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
            temperature=0.3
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
            temperature=0.3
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
