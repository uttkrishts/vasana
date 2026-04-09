"""Constants for drill-down service and assessment anchoring."""

from enum import IntEnum
from typing import Final

MAX_SOURCES_DEFAULT: Final[int] = 3
"""Default maximum number of sources to return in grouped drill-down."""

MAX_SECTIONS_PER_SOURCE: Final[int] = 5
"""Maximum number of sections to return per source to prevent huge responses."""


class AssessmentType(IntEnum):
    """
    Priority ordering for assessment types.

    Lower values indicate higher priority in display ordering.
    Clinical data (labs, vitals) should appear before behavioral assessments.
    """

    LAB_REPORTS = 1
    VITALS = 2
    PHYSICAL_EXAMINATION = 3
    CHEST_XRAY = 4
    ULTRASOUND = 5
    SLEEP_QUALITY = 6
    STRESS_PRESENCE = 7
    ANXIETY_SEVERITY = 8
    ALCOHOL_CONSUMPTION = 9
    HAPPINESS_LEVELS = 10
    QUALITY_OF_LIFE = 11
    SOCIAL_SUPPORT = 12


ANCHOR_OVERRIDES: Final[dict[str, list[str]]] = {
    # Labs - High priority clinical data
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
        "Cholesterol",  # Generic term
    ],
    # Vitals - Critical measurements
    "vitals": [
        "Blood Pressure",
        "BP",
        "Heart Rate",
        "BMI",
        "Pulse",
        "Temperature",
        "Respiratory Rate",
        "Oxygen Saturation",
        "SpO2",
    ],
    # Physical examinations
    "physical_examination_plan": [
        "Abdomen",
        "Cardiac",
        "Lungs",
        "HEENT",
        "Neck",
        "Neuro",
        "Neurological",
        "Skin",
        "Extremities",
        "Back",
        "Physical Examination",
        "Physical Exam",
    ],
    # Imaging studies - Chest X-Ray
    "chest_xray": [
        "Chest X-Ray",
        "X-Ray",
        "Chest",
        "CXR",
        "Radiograph",
    ],
    # Imaging studies - Ultrasound
    "ultrasound": [
        "Ultrasound",
        "Thyroid Nodule",
        "Thyroid Cyst",
        "Sonography",
        "Echo",
    ],
    # Wellness / Behavioral - Sleep
    "sleep quality": [
        "Sleep",
        "Insomnia",
        "Sleep Quality",
        "Sleep Patterns",
    ],
    # Wellness / Behavioral - Stress
    "stress presence": [
        "Stress",
        "Stress Level",
        "Stressed",
    ],
    # Wellness / Behavioral - Anxiety
    "anxiety severity": [
        "Anxiety",
        "Anxious",
        "Worry",
    ],
    # Wellness / Behavioral - Alcohol
    "alcohol consumption": [
        "Alcohol",
        "Drinking",
        "Alcohol Use",
    ],
    # Wellness / Behavioral - Happiness
    "happiness levels": [
        "Happiness",
        "Mood",
        "Well-being",
    ],
    # Wellness / Behavioral - Quality of Life
    "quality of life": [
        "Quality of Life",
        "QOL",
        "Life Quality",
    ],
    # Wellness / Behavioral - Social Support
    "social support": [
        "Social Support",
        "Support System",
        "Family Support",
    ],
}
"""
Mapping of assessment names (lowercase) to anchor texts in summaries.

When an assessment_name contains any of these keys, the associated anchor
texts are used to identify drillable terms in the summary. If no match is
found, the assessment_name itself is used as the anchor.

Example:
    If assessment_name is "Lab Reports - Chemistry", it matches "lab reports"
    and uses all the lab-related anchors like "LDL Cholesterol", etc.
"""


SOURCE_PRIORITY: Final[dict[str, int]] = {
    "lab reports": AssessmentType.LAB_REPORTS,
    "vitals": AssessmentType.VITALS,
    "physical_examination_plan": AssessmentType.PHYSICAL_EXAMINATION,
    "chest_xray": AssessmentType.CHEST_XRAY,
    "ultrasound": AssessmentType.ULTRASOUND,
    "sleep quality": AssessmentType.SLEEP_QUALITY,
    "stress presence": AssessmentType.STRESS_PRESENCE,
    "anxiety severity": AssessmentType.ANXIETY_SEVERITY,
    "alcohol consumption": AssessmentType.ALCOHOL_CONSUMPTION,
    "happiness levels": AssessmentType.HAPPINESS_LEVELS,
    "quality of life": AssessmentType.QUALITY_OF_LIFE,
    "social support": AssessmentType.SOCIAL_SUPPORT,
}
"""
Priority ordering for source display.

Lower numbers indicate higher priority (appear first).
Clinical data (labs, vitals, physical exam) prioritized over behavioral assessments.
Unknown assessments get priority 999 (appear last).
"""


DEFAULT_SOURCE_PRIORITY: Final[int] = 999
"""Default priority for assessment types not in SOURCE_PRIORITY mapping."""


def get_assessment_priority(assessment_name: str) -> int:
    """
    Get priority value for an assessment name.
    Args:
        assessment_name: Name of assessment (case-insensitive)
    Returns:
        Priority integer (lower = higher priority)
    """
    return SOURCE_PRIORITY.get(assessment_name.lower(), DEFAULT_SOURCE_PRIORITY)


def get_anchor_texts(assessment_name: str) -> list[str]:
    """
    Get anchor texts for an assessment name.
    Args:
        assessment_name: Name of assessment (case-insensitive)
    Returns:
        List of anchor texts, or [assessment_name] if no match
    """
    name_lower = assessment_name.lower()

    # Check each pattern in override mapping
    for pattern, anchors in ANCHOR_OVERRIDES.items():
        if pattern in name_lower:
            return anchors

    # Fallback to assessment name itself
    return [assessment_name]
