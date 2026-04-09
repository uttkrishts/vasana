"""Service to identify drillable items in a summary and fetch detailed analyses."""

import logging
import re
from functools import lru_cache
from typing import Optional, Set

from backend.api.schema import (
    DrillDownItem,
    FullAnalysisResponse,
    GroupedDrillDownResponse,
    SectionResponse,
    SourceGroupResponse,
)
from backend.core.constants import (
    MAX_SECTIONS_PER_SOURCE,
    MAX_SOURCES_DEFAULT,
    get_anchor_texts,
    get_assessment_priority,
)
from backend.core.database.repositories import ExpertWorkerAnalysisRepository

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _get_repo() -> ExpertWorkerAnalysisRepository:
    """Get cached repository instance."""
    return ExpertWorkerAnalysisRepository()


def format_assessment_name(name: str) -> str:
    return name.replace("_", " ").title()


def _parse_sections(analysis_text: str) -> list[SectionResponse]:
    """Split analysis markdown into structured sections by headings."""
    heading_pattern = re.compile(
        r"^(?:" r"(#{1,6})\s+(.+)" r"|" r"\*\*([^*]+?)(?::)?\*\*\s*$" r")",
        re.MULTILINE,
    )

    matches = list(heading_pattern.finditer(analysis_text))

    if not matches:
        return [
            SectionResponse(
                heading="Full Analysis", content=analysis_text.strip(), level=1
            )
        ]

    sections: list[SectionResponse] = []

    for i, match in enumerate(matches):
        if match.group(1):
            level = len(match.group(1))
            heading = match.group(2).strip()
        else:
            level = 3
            heading = match.group(3).strip().rstrip(":")

        content_start = match.end()
        content_end = (
            matches[i + 1].start() if i + 1 < len(matches) else len(analysis_text)
        )
        content = analysis_text[content_start:content_end].strip()

        if content:
            sections.append(
                SectionResponse(heading=heading, content=content, level=level)
            )

    return sections


def _find_relevant_sections(
    sections: list[SectionResponse],
    anchor_text: str,
    max_sections: int = MAX_SECTIONS_PER_SOURCE,
) -> list[SectionResponse]:
    """Find sections whose heading or content mentions the anchor text."""
    anchor_lower = anchor_text.lower()

    matched = [
        s for s in sections if anchor_lower in (s.heading + " " + s.content).lower()
    ]

    if not matched:
        return sections[:max_sections]

    return matched[:max_sections]


def _fetch_analyses(
    member_id: str,
    ticket_number: int,
    summary_id: Optional[int] = None,
):
    """Fetch analyses using existing repository methods."""
    repo = _get_repo()

    if summary_id:
        analyses = repo.get_by_summary(summary_id)
        logger.debug("Fetched %d analyses for summary_id=%s", len(analyses), summary_id)
    else:
        analyses = repo.get_by_member_ticket(member_id, ticket_number)
        logger.debug(
            "Fetched %d analyses for member=%s ticket=%s",
            len(analyses),
            member_id,
            ticket_number,
        )

    return analyses


def _find_matching_anchors(text: str, available_anchors: list[str]) -> Set[str]:
    """
    Find anchors that match as whole words/phrases in text.
    Prioritizes longest matches to prevent partial matching.
    """
    text_lower = text.lower()
    matched_anchors = set()
    matched_positions = set()  # Track character positions already matched

    # Sort by length (longest first) to match complete phrases before substrings
    sorted_anchors = sorted(available_anchors, key=len, reverse=True)

    for anchor in sorted_anchors:
        anchor_lower = anchor.lower()

        # Use word boundary matching
        pattern = r"\b" + re.escape(anchor_lower) + r"\b"

        for match in re.finditer(pattern, text_lower):
            start, end = match.span()

            # Check if this position overlaps with an already matched (longer) phrase
            if not any(pos in matched_positions for pos in range(start, end)):
                matched_anchors.add(anchor)
                # Mark these positions as used
                matched_positions.update(range(start, end))
                break  # Found this anchor, move to next

    return matched_anchors


def build_drill_downs(
    summary_text: str,
    member_id: str,
    ticket_number: int,
    summary_id: Optional[int] = None,
) -> list[DrillDownItem]:
    """
    Scan the summary for terms that have stored analyses.
    Groups multiple analyses under a single anchor.
    """
    analyses = _fetch_analyses(member_id, ticket_number, summary_id)

    if not analyses:
        logger.info(
            "No worker analyses found for member=%s ticket=%s",
            member_id,
            ticket_number,
        )
        return []

    # Collect all possible anchors from all analyses
    all_possible_anchors = []
    anchor_to_analyses = {}  # Map anchor -> list of analyses

    for analysis in analyses:
        anchors = get_anchor_texts(analysis.assessment_name)

        for anchor in anchors:
            all_possible_anchors.append(anchor)

            if anchor not in anchor_to_analyses:
                anchor_to_analyses[anchor] = []
            anchor_to_analyses[anchor].append(analysis)

    # Find which anchors actually appear in summary (longest match first)
    matched_in_summary = _find_matching_anchors(summary_text, all_possible_anchors)

    if not matched_in_summary:
        logger.info(
            "No anchors matched in summary for member=%s ticket=%s",
            member_id,
            ticket_number,
        )
        return []

    # Build drill-down items for matched anchors
    anchor_sources: dict[str, list[dict]] = {}

    for anchor in matched_in_summary:
        for analysis in anchor_to_analyses[anchor]:
            # Verify anchor also appears in the analysis text
            if not _find_matching_anchors(analysis.analysis_text, [anchor]):
                continue

            source_data = {
                "id": analysis.id,
                "assessment_name": analysis.assessment_name,
                "category": analysis.worker_type,
                "assessment_type": analysis.assessment_type,
            }

            if anchor not in anchor_sources:
                anchor_sources[anchor] = []

            existing_ids = {s["id"] for s in anchor_sources[anchor]}
            if source_data["id"] not in existing_ids:
                anchor_sources[anchor].append(source_data)

    drill_downs: list[DrillDownItem] = []

    for anchor_text, sources_data in anchor_sources.items():
        sources_data.sort(key=lambda s: get_assessment_priority(s["assessment_name"]))

        drill_downs.append(
            DrillDownItem(
                category=anchor_text,
                content=f"Drill-down available for {len(sources_data)} source(s)",
                confidence=None,
            )
        )

    logger.info(
        "Built %d drill-down anchors from %d analyses for member=%s ticket=%s",
        len(drill_downs),
        len(analyses),
        member_id,
        ticket_number,
    )
    return drill_downs


def get_grouped_drill_down(
    anchor_text: str,
    member_id: str,
    ticket_number: int,
    summary_id: Optional[int] = None,
    max_sources: int = MAX_SOURCES_DEFAULT,
) -> Optional[GroupedDrillDownResponse]:
    """Fetch all analyses for a member+ticket, filter sections by anchor_text."""
    analyses = _fetch_analyses(member_id, ticket_number, summary_id)

    if not analyses:
        logger.warning(
            "No analyses found for member=%s ticket=%s", member_id, ticket_number
        )
        return None

    groups: list[SourceGroupResponse] = []

    for analysis in analyses:
        # Use whole-word matching instead of substring
        if not _find_matching_anchors(analysis.analysis_text, [anchor_text]):
            continue

        all_sections = _parse_sections(analysis.analysis_text)
        focused = _find_relevant_sections(all_sections, anchor_text)

        groups.append(
            SourceGroupResponse(
                source_id=analysis.id,
                source_name=format_assessment_name(analysis.assessment_name),
                source_category=analysis.worker_type,
                assessment_type=analysis.assessment_type,
                focused_sections=focused,
                total_sections=len(all_sections),
                shown_sections=len(focused),
            )
        )

    if not groups:
        logger.info(
            "No groups found for anchor='%s' member=%s ticket=%s",
            anchor_text,
            member_id,
            ticket_number,
        )
        return None

    groups.sort(key=lambda g: get_assessment_priority(g.source_name))

    total_sources = len(groups)
    truncated_groups = groups[:max_sources]

    return GroupedDrillDownResponse(
        anchor_text=anchor_text,
        groups=truncated_groups,
        total_sources=total_sources,
        shown_sources=len(truncated_groups),
        remaining_sources=total_sources - len(truncated_groups),
    )


def get_full_analysis(analysis_id: int) -> Optional[FullAnalysisResponse]:
    """Fetch ALL sections of a single analysis."""
    repo = _get_repo()
    analysis = repo.get_by_id(analysis_id)

    if not analysis:
        logger.warning("Analysis not found: %s", analysis_id)
        return None

    all_sections = _parse_sections(analysis.analysis_text)

    return FullAnalysisResponse(
        source_id=analysis.id,
        source_name=format_assessment_name(analysis.assessment_name),
        source_category=analysis.worker_type,
        assessment_type=analysis.assessment_type,
        sections=all_sections,
        total_sections=len(all_sections),
        created_at=(analysis.created_at.isoformat() if analysis.created_at else None),
    )
