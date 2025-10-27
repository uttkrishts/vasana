"""Supervisor agent for orchestrating the multi-agent system."""

from typing import Any
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent
from backend.config.settings import settings
from backend.core.agents.workers import (
    create_worker_tool, 
    create_lab_report_worker,
    create_plan_expert_tool, 
    create_nutrition_expert_tool,
    create_retrieve_content_tool
)
from backend.core.prompts import PROMPTS


def build_supervisor() -> Any:
    """
    Build and return the supervisor agent with all worker tools.
    
    Returns:
        Compiled supervisor agent
    """
    # Create worker tools
    wellness_tool = create_worker_tool("wellness")
    behavior_tool = create_worker_tool("behavior")
    physical_tool = create_worker_tool("physical")
    lab_report_tool = create_lab_report_worker()
    plan_tool = create_plan_expert_tool()
    nutrition_tool = create_nutrition_expert_tool()
    retrieve_tool = create_retrieve_content_tool()
    
    # Create supervisor model
    supervisor_model = ChatOpenAI(
        api_key=settings.openai.api_key,
        model=settings.openai.model_supervisor,
        temperature=settings.openai.temperature_supervisor
    )
    
    # Create supervisor agent
    supervisor_agent = create_react_agent(
        model=supervisor_model,
        tools=[wellness_tool, behavior_tool, physical_tool, lab_report_tool, plan_tool, nutrition_tool, retrieve_tool],
        name="supervisor",
        prompt=PROMPTS["supervisor"],
    )
    
    return supervisor_agent
