"""Service to identify drillable items in a summary and fetch detailed analyses."""

import logging
import re
from dataclasses import asdict, dataclass
from typing import Any

from backend.core.database.repositories import ExpertWorkerAnalysisRepository

logger = logging.getLogger(__name__)

# Maps assessment_name (lowercase substring match) → anchor texts in the summary.
# If an assessment_name doesn't match any key, the assessment_name itself is used.
ANCHOR_OVERRIDES: dict[str, list[str]] = {
    # Labs
    "lab reports": [
        "LDL Cholesterol",
        "HDL Cholesterol",
        "Triglycerides",
        "Total Cholesterol",
        "TSH",
        "Uric Acid",
        "Hemoglobin A1c",
        "C-Reactive Protein",
        "Glucose",
        "Fasting Glucose",
        "A1c",
    ],
    # Physical / Imaging
    "vitals": [
        "Blood Pressure",
        "BP",
        "Heart Rate",
        "BMI",
    ],
    "physical_examination_plan": [
        "Abdomen",
        "Cardiac",
        "Lungs",
        "HEENT",
        "Neck",
        "Neuro",
        "Skin",
        "Extremities",
        "Back",
        "Physical Examination",
    ],
    "chest_xray": [
        "Chest X-Ray",
        "X-Ray",
        "Chest",
    ],
    "ultrasound": [
        "Ultrasound",
        "Thyroid Nodule",
        "Thyroid Cyst",
    ],
    # Wellness / Behavioral
    "sleep quality": ["Sleep"],
    "stress presence": ["Stress"],
    "anxiety severity": ["Anxiety"],
    "alcohol consumption": ["Alcohol"],
    "happiness levels": ["Happiness"],
    "quality of life": ["Quality of Life"],
    "social support": ["Social Support"],
}

# Priority ordering by assessment_name — labs/vitals first, behavioral last
SOURCE_PRIORITY: dict[str, int] = {
    "lab reports": 1,
    "vitals": 2,
    "physical_examination_plan": 3,
    "chest_xray": 4,
    "ultrasound": 5,
    "sleep quality": 6,
    "stress presence": 7,
    "anxiety severity": 8,
    "alcohol consumption": 9,
    "happiness levels": 10,
    "quality of life": 11,
    "social support": 12,
}

MAX_SOURCES_DEFAULT = 3

_repo = None


def _get_repo() -> ExpertWorkerAnalysisRepository:
    global _repo
    if _repo is None:
        _repo = ExpertWorkerAnalysisRepository()
    return _repo


@dataclass
class AnalysisSection:
    heading: str
    content: str
    level: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _parse_sections(analysis_text: str) -> list[AnalysisSection]:
    """Split analysis markdown into sections by headings."""
    heading_pattern = re.compile(
        r"^(?:" r"(#{1,6})\s+(.+)" r"|" r"\*\*([^*]+?)(?::)?\*\*\s*$" r")",
        re.MULTILINE,
    )

    matches = list(heading_pattern.finditer(analysis_text))

    if not matches:
        return [
            AnalysisSection(
                heading="Full Analysis", content=analysis_text.strip(), level=1
            )
        ]

    sections: list[AnalysisSection] = []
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
                AnalysisSection(heading=heading, content=content, level=level)
            )

    return sections


def _find_relevant_sections(
    sections: list[AnalysisSection], anchor_text: str
) -> list[AnalysisSection]:
    """Find sections whose heading or content mentions the anchor text."""
    anchor_lower = anchor_text.lower()
    matched = [
        s for s in sections if anchor_lower in (s.heading + " " + s.content).lower()
    ]
    return matched if matched else sections


@dataclass
class DrillDownSource:
    id: int
    assessment_name: str
    category: str  # worker_type (parallel_batch for all your cases)
    assessment_type: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DrillDownItem:
    anchor_text: str
    sources: list[DrillDownSource]

    def to_dict(self) -> dict[str, Any]:
        return {
            "anchor_text": self.anchor_text,
            "sources": [s.to_dict() for s in self.sources],
        }


def _find_anchors_for_analysis(analysis) -> list[str]:
    """Determine which anchor texts map to this analysis."""
    name_lower = analysis.assessment_name.lower()
    for pattern, anchors in ANCHOR_OVERRIDES.items():
        if pattern in name_lower:
            return anchors
    return [analysis.assessment_name]


def _source_sort_key(source: DrillDownSource) -> int:
    """Sort sources by priority using assessment_name."""
    return SOURCE_PRIORITY.get(source.assessment_name.lower(), 99)


def _fetch_analyses(
    member_id: str,
    ticket_number: int,
    summary_id: int | None = None,
):
    """Fetch analyses using existing repository methods."""
    repo = _get_repo()
    if summary_id:
        return repo.get_by_summary(summary_id)
    return repo.get_by_member_ticket(member_id, ticket_number)


def build_drill_downs(
    summary_text: str,
    member_id: str,
    ticket_number: int,
    summary_id: int | None = None,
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

    summary_lower = summary_text.lower()
    anchor_sources: dict[str, list[DrillDownSource]] = {}

    for analysis in analyses:
        anchors = _find_anchors_for_analysis(analysis)
        analysis_lower = analysis.analysis_text.lower()

        for anchor in anchors:
            # Anchor must exist in both summary and analysis text
            if anchor.lower() not in summary_lower:
                continue
            if anchor.lower() not in analysis_lower:
                continue

            source = DrillDownSource(
                id=analysis.id,
                assessment_name=analysis.assessment_name,
                category=analysis.worker_type,
                assessment_type=analysis.assessment_type,
            )

            if anchor not in anchor_sources:
                anchor_sources[anchor] = []

            existing_ids = {s.id for s in anchor_sources[anchor]}
            if source.id not in existing_ids:
                anchor_sources[anchor].append(source)

    drill_downs: list[DrillDownItem] = []
    for anchor_text, sources in anchor_sources.items():
        sources.sort(key=_source_sort_key)
        drill_downs.append(DrillDownItem(anchor_text=anchor_text, sources=sources))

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
    summary_id: int | None = None,
    max_sources: int = MAX_SOURCES_DEFAULT,
) -> dict[str, Any] | None:
    """
    Fetch all analyses for a member+ticket, filter sections by anchor_text,
    group by source.
    """
    analyses = _fetch_analyses(member_id, ticket_number, summary_id)

    if not analyses:
        return None

    anchor_lower = anchor_text.lower()
    groups: list[dict[str, Any]] = []

    for analysis in analyses:
        if anchor_lower not in analysis.analysis_text.lower():
            continue

        all_sections = _parse_sections(analysis.analysis_text)
        focused = _find_relevant_sections(all_sections, anchor_text)

        groups.append(
            {
                "source_id": analysis.id,
                "source_name": analysis.assessment_name,
                "source_category": analysis.worker_type,
                "assessment_type": analysis.assessment_type,
                "focused_sections": [s.to_dict() for s in focused],
                "total_sections": len(all_sections),
                "shown_sections": len(focused),
            }
        )

    if not groups:
        return None

    # Sort by assessment_name priority, not worker_type
    groups.sort(key=lambda g: SOURCE_PRIORITY.get(g["source_name"].lower(), 99))

    total_sources = len(groups)
    truncated = groups[:max_sources]

    return {
        "anchor_text": anchor_text,
        "groups": truncated,
        "total_sources": total_sources,
        "shown_sources": len(truncated),
        "remaining_sources": total_sources - len(truncated),
    }


def get_full_analysis(analysis_id: int) -> dict[str, Any] | None:
    """Fetch ALL sections of a single analysis."""
    repo = _get_repo()
    analysis = repo.get_by_id(analysis_id)

    if not analysis:
        logger.warning("Analysis not found: %s", analysis_id)
        return None

    all_sections = _parse_sections(analysis.analysis_text)

    return {
        "source_id": analysis.id,
        "source_name": analysis.assessment_name,
        "source_category": analysis.worker_type,
        "assessment_type": analysis.assessment_type,
        "sections": [s.to_dict() for s in all_sections],
        "total_sections": len(all_sections),
        "created_at": (
            analysis.created_at.isoformat() if analysis.created_at else None
        ),
    }
