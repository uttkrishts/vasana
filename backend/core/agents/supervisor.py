"""Supervisor agent for orchestrating the multi-agent system."""

from typing import Any

from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

from backend.config.settings import settings
from backend.core.agents.workers import (
    create_lab_report_worker,
    create_nutrition_expert_tool,
    create_parallel_batch_worker,
    create_plan_expert_tool,
    create_retrieve_content_tool,
    create_worker_tool,
)
from backend.core.prompts import PROMPTS


def build_supervisor(use_parallel: bool = True, for_member: bool = False) -> Any:
    """
    Build and return the supervisor agent with all worker tools.

    Args:
        use_parallel: If True, uses parallel batch worker for faster processing (default: True)

    Returns:
        Compiled supervisor agent
    """
    # Create supervisor model
    supervisor_model = ChatOpenAI(
        api_key=settings.openai.api_key,
        model=settings.openai.model_supervisor,
        temperature=settings.openai.temperature_supervisor,
        timeout=settings.openai.timeout,
        max_retries=settings.openai.max_retries,
    )
    prompt = PROMPTS["member_facing_summary"] if for_member else PROMPTS["supervisor"]
    if use_parallel:
        # Use parallel batch worker for significantly faster processing
        parallel_batch_tool = create_parallel_batch_worker()
        plan_tool = create_plan_expert_tool()
        nutrition_tool = create_nutrition_expert_tool()
        retrieve_tool = create_retrieve_content_tool()

        # Create supervisor agent with parallel processing
        supervisor_agent = create_react_agent(
            model=supervisor_model,
            tools=[parallel_batch_tool, plan_tool, nutrition_tool, retrieve_tool],
            name="supervisor",
            prompt=prompt,
        )
    else:
        # Original sequential processing (kept for compatibility)
        wellness_tool = create_worker_tool("wellness")
        behavior_tool = create_worker_tool("behavior")
        physical_tool = create_worker_tool("physical")
        lab_report_tool = create_lab_report_worker()
        plan_tool = create_plan_expert_tool()
        nutrition_tool = create_nutrition_expert_tool()
        retrieve_tool = create_retrieve_content_tool()

        supervisor_agent = create_react_agent(
            model=supervisor_model,
            tools=[
                wellness_tool,
                behavior_tool,
                physical_tool,
                lab_report_tool,
                plan_tool,
                nutrition_tool,
                retrieve_tool,
            ],
            name="supervisor",
            prompt=prompt,
        )

    return supervisor_agent
