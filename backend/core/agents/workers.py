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
            return json.dumps(results, ensure_ascii=False)
        
        return asyncio.run(process())
    
    return worker_tool


def create_plan_expert_tool() -> Any:
    """Create the plan expert tool for final summary generation."""
    @tool(
        "plan_expert",
        description="Generate comprehensive clinical summary from specialist reports.",
        return_direct=False,
    )
    def plan_expert_tool(assessment_reports: List[Dict[str, Any]]) -> str:
        """Generate final clinical summary."""
        model = ChatOpenAI(
            api_key=settings.openai.api_key,
            model=settings.openai.model_worker, 
            temperature=0.3
        )
        
        messages = [
            SystemMessage(content=PROMPTS["plan_expert"]),
            HumanMessage(content=json.dumps(assessment_reports, ensure_ascii=False)),
        ]
        
        async def generate():
            response = await model.ainvoke(messages)
            return response.content
        
        return asyncio.run(generate())
    
    return plan_expert_tool


def create_nutrition_expert_tool() -> Any:
    """Create the nutrition expert tool to enhance clinical summary with nutrition recommendations."""
    @tool(
        "nutrition_expert",
        description="Add detailed nutrition recommendations to the clinical summary.",
        return_direct=False,
    )
    def nutrition_expert_tool(clinical_summary: str) -> str:
        """Enhance clinical summary with nutrition recommendations."""
        model = ChatOpenAI(
            api_key=settings.openai.api_key,
            model=settings.openai.model_worker, 
            temperature=0.3
        )
        
        messages = [
            SystemMessage(content=PROMPTS["nutrition_expert"]),
            HumanMessage(content=clinical_summary),
        ]
        
        async def generate():
            response = await model.ainvoke(messages)
            return response.content
        
        return asyncio.run(generate())
    
    return nutrition_expert_tool
