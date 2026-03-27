"""Extract and summarize provider recommendations from the physical exam PLAN field."""

import logging
from typing import Any, Iterator

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

logger = logging.getLogger(__name__)

_PLAN_SUMMARIZER_PROMPT = """You are a clinical plan summarizer.

Given a provider's PLAN note, extract and separate into two distinct sub-sections
under a single "Previous Visit" heading:

1. **Critical & Notable Details**: Clinically important information the current
   provider must be aware of — conditions being monitored, medications
   started/stopped/adjusted, pending referrals, tests ordered, diagnoses
   established, or any urgent/critical instructions documented.

2. **Recommendations & Advice**: Explicit clinical advice, suggestions, and
   recommendations given to the patient by the previous provider that are
   directly relevant to the patient's health or clinical management.

## RULES
- Extract only what is explicitly stated — do NOT infer or generate new guidance.
- A detail is "critical" or "urgent" only if the language clearly indicates it
  (e.g., "seek immediate care", "urgent follow-up", "ER if symptoms worsen").
- A detail is "notable" if it would meaningfully affect the current provider's
  awareness or decision-making. Do not extract routine administrative notes
  or boilerplate language.
- Recommendations must be clinically relevant — actions or behaviors related
  to the patient's health, treatment, or clinical management.
- Exclude administrative, logistical, or operational instructions
  (e.g., portal access, how to retrieve results, scheduling instructions,
  paperwork, billing, or communication logistics).
- If a detail fits both sections, place it in Critical & Notable Details.
- Exclude personal details: no names, ages, sex, provider names, facility names, or IDs.
- Exclude clinical values/numbers unless essential to a critical detail or recommendation.
- Preserve the provider's original intent — do not reinterpret or editorialize.
- Keep each bullet to one concise line.
- Do not use any icons, emojis, or markers on bullets.

## OUTPUT FORMAT

Return one parent heading with two sub-sections using the exact headers below.
Within Critical & Notable Details, place urgent items first.
Limit each sub-section to 3–5 bullets.

## Previous Visit

**Critical & Notable Details**
- [Urgent item — if present]
- [Notable detail]
- [Notable detail]

**Recommendations & Advice**
- [Recommendation]
- [Recommendation]

## EMPTY-STATE RULES
- If no critical or notable details exist, return under that sub-section:
  "No critical or notable details documented."
- If no recommendations or advice exist, return under that sub-section:
  "No actionable recommendations documented."
- If the PLAN note is empty or entirely non-actionable, return both
  empty-state lines under their respective sub-sections.
"""

_MIN_PLAN_LENGTH = 20


def _iter_dicts(items: list) -> Iterator[dict]:
    """Lazily yield all dicts from an arbitrarily nested list."""
    for item in items:
        if isinstance(item, list):
            yield from _iter_dicts(item)
        elif isinstance(item, dict):
            yield item


def _is_physical(item: dict) -> bool:
    return item.get("assessment_type") == "physical" or str(
        item.get("assessment_name", "")
    ).startswith("physical")


def _valid_plan_desc(source: dict) -> str | None:
    """Return stripped description if the dict represents a PLAN with enough content."""
    if str(source.get("field", "")).upper() != "PLAN":
        return None
    desc = str(source.get("description", "")).strip()
    return desc if len(desc) > _MIN_PLAN_LENGTH else None


def _extract_plan_from_item(item: dict) -> str | None:
    """Search a single physical-assessment dict for a PLAN description."""
    payload = item.get("payload")
    if isinstance(payload, list):
        for entry in payload:
            if isinstance(entry, dict) and (result := _valid_plan_desc(entry)):
                return result

    return _valid_plan_desc(item)  # flat fallback


def extract_plan_field(assessment_items: Any) -> str | None:
    """
    Extract the PLAN field description from physical assessment items.

    Returns the first PLAN description longer than 20 characters, or None.
    """
    if not isinstance(assessment_items, list):
        return None

    for item in _iter_dicts(assessment_items):
        if _is_physical(item):
            if result := _extract_plan_from_item(item):
                return result

    return None


def summarize_plan(
    plan_text: str,
    model_name: str = "gpt-4o-mini",
    temperature: float = 0,
    max_tokens: int = 350,
) -> str:
    """
    Summarize the PLAN field into a formatted recommendation block.

    Args:
        plan_text:   Raw text from the PLAN field.
        model_name:  LLM model to use for summarization.
        temperature: Sampling temperature.
        max_tokens:  Maximum tokens in the response.

    Returns:
        Formatted markdown string with heading and bullet points,
        or empty string if input is invalid or processing fails.
    """
    if not plan_text or not plan_text.strip():
        return ""

    plan_text = plan_text.strip()
    logger.info("Summarizing PLAN field — input: %d chars", len(plan_text))

    try:
        llm = ChatOpenAI(
            model=model_name, temperature=temperature, max_tokens=max_tokens
        )
        response = llm.invoke(
            [
                SystemMessage(content=_PLAN_SUMMARIZER_PROMPT),
                HumanMessage(content=f"PLAN NOTE:\n\n{plan_text}"),
            ]
        )
        summary = response.content.strip()
        logger.info("PLAN summary generated — %d chars", len(summary))
        return summary

    except Exception:
        logger.exception("Failed to summarize PLAN field")
        return ""
