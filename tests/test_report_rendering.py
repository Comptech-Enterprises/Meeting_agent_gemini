"""Offline checks for report normalisation and PDF rendering (no Gemini calls)."""
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from gemini_client import normalize_analysis  # noqa: E402
from pdf_report import build_pdf  # noqa: E402

RAW = {
    "company_info": {"company_name": "Sample Co", "award_category": "Best Company to Work For – Medium"},
    "executive_overview": "Overview paragraph.",
    "pillars_analysis": [{"pillar_name": "Attraction & Onboarding", "initiatives_and_practices": "Structured onboarding.",
                          "supporting_evidence": "legacy"}],
    "key_findings_and_impact": {"measurable_outcomes": [
        {"metric_name": "Retention", "baseline_or_previous": "95%", "achieved_result": "98%", "context_and_significance": "Before and after"}]},
    "feedback_and_next_steps": {
        "key_observations": ["Obs"], "areas_of_opportunity": ["Opp"], "suggested_next_steps": ["Step"],
        "jury_observations": [{"jury_topic_or_question": "legacy"}],
    },
    "conclusion": "Conclusion paragraph.",
}


def test_normalize_new_structure():
    a = normalize_analysis(RAW)
    assert set(a["feedback_and_next_steps"]) == {"key_observations", "areas_of_opportunity", "suggested_next_steps"}
    assert "supporting_evidence" not in a["pillars_analysis"][0]


def test_pdf_text_and_numbering():
    fitz = pytest.importorskip("fitz")
    with tempfile.TemporaryDirectory() as d:
        pdf = build_pdf(normalize_analysis(RAW), "x.mp4", "EHA-TEST", datetime.now().astimezone(), out_dir=Path(d))
        text = "\n".join(p.get_text() for p in fitz.open(pdf))
    for expected in ["1. Executive Overview", "2. Employee Initiatives", "3. Key Findings",
                     "4. Feedback & Next Steps", "5. Conclusion", "Key Observations",
                     "Areas of Opportunity", "Suggested Next Steps",
                     "All figures and outcomes below are as reported by the organisation"]:
        assert expected in text, expected
    for banned in ["Jury", "Judging", "AI-Generated", "Supporting Evidence", "2. Executive Overview", "6. Conclusion"]:
        assert banned not in text, banned


def test_multiple_presentations_note_excluded_from_client_pdf():
    fitz = pytest.importorskip("fitz")
    raw = {
        **RAW,
        "multiple_presentations_detected": "Second presentation for eSanad begins at 30:22.",
    }
    a = normalize_analysis(raw)
    assert a["multiple_presentations_detected"] == "Second presentation for eSanad begins at 30:22."
    with tempfile.TemporaryDirectory() as d:
        pdf = build_pdf(a, "x.mp4", "EHA-MULTI", datetime.now().astimezone(), out_dir=Path(d))
        text = "\n".join(p.get_text() for p in fitz.open(pdf))
    assert "eSanad" not in text


def test_long_presenter_not_truncated():
    fitz = pytest.importorskip("fitz")
    presenter = "Sevil Ryshatova, HR Director and Eugen-Iulian Serban, Head of Sales & Operations"
    raw = {
        **RAW,
        "company_info": {
            **RAW["company_info"],
            "presenter_name_and_designation": presenter,
        },
    }
    with tempfile.TemporaryDirectory() as d:
        pdf = build_pdf(normalize_analysis(raw), "x.mp4", "EHA-LONG", datetime.now().astimezone(), out_dir=Path(d))
        text = " ".join(" ".join(p.get_text() for p in fitz.open(pdf)).split())
    assert "Head of Sales & Operations" in text


def test_section_3_heading_not_orphaned():
    fitz = pytest.importorskip("fitz")
    # Build a 6-pillar Livrichy-shaped report so Section 3 lands near the page-2 boundary.
    long_para = (
        "The organisation introduced a multi-stage programme covering induction, weekly manager "
        "alignment, operational training, and peer coaching across teams to support new joiners "
        "and experienced staff alike throughout their first ninety days and beyond."
    )
    raw = {
        **RAW,
        "executive_overview": f"{long_para}\n\n{long_para}",
        "pillars_analysis": [
            {"pillar_name": name, "initiatives_and_practices": long_para}
            for name in [
                "Attraction & Onboarding",
                "Learning & Growth",
                "Well-being",
                "Leadership & Strategy",
                "Culture",
                "Retention & Exit",
            ]
        ],
    }
    with tempfile.TemporaryDirectory() as d:
        pdf = build_pdf(normalize_analysis(raw), "x.mp4", "EHA-ORPHAN", datetime.now().astimezone(), out_dir=Path(d))
        pages = [p.get_text() for p in fitz.open(pdf)]
    sec3_pages = [i for i, t in enumerate(pages) if "3. Key Findings & Impact" in t]
    assert len(sec3_pages) == 1
    assert "Reported Outcomes & Comparative Figures" in pages[sec3_pages[0]]


def test_section_2_heading_not_orphaned_on_page_1():
    fitz = pytest.importorskip("fitz")
    # Reproduce the exact 5-page Livrichy Page 1 length (wrapped headcount + 2 long overview paragraphs)
    # that previously pushed Section 2 near y=225 so its heading sat alone at the bottom of Page 1.
    ov1 = (
        "Livrichy Real Estate is a Dubai-based real estate brokerage established in March 2023 in Dubai Hills, "
        "operating across off-plan, secondary, leasing, and investment advisory services. Following an ownership "
        "transition in April 2025 that left the organisation under-resourced, company leadership set a target to "
        "rebuild the sales division to 60 agents under the EHA framework of Rationale, Execution, Impact, and Conclusion."
    )
    ov2 = (
        "The session covered recruitment through a full-day training trial, tiered onboarding, weekly technical "
        "development, regular team rituals, and anonymous feedback channels. During the Q&A, discussion covered "
        "staff turnover rates, attrition benchmarks across Dubai real estate brokerages, commission-only sales "
        "pressures, and the reasons behind three staff departures."
    )
    raw = {
        **RAW,
        "company_info": {
            **RAW["company_info"],
            "employee_headcount": "65 licensed agents (+18 in training pending team acceptance)",
            "presenter_name_and_designation": "Sevil Ryshatova, HR Director; Eugen-Iulian Serban, Secondary Head of Sales",
        },
        "executive_overview": f"{ov1}\n\n{ov2}",
        "pillars_analysis": [
            {
                "pillar_name": "Attraction & Onboarding",
                "initiatives_and_practices": ov1,
            },
        ],
    }
    with tempfile.TemporaryDirectory() as d:
        pdf = build_pdf(normalize_analysis(raw), "x.mp4", "EHA-SEC2", datetime.now().astimezone(), out_dir=Path(d))
        pages = [p.get_text() for p in fitz.open(pdf)]
    sec2_pages = [i for i, t in enumerate(pages) if "2. Employee Initiatives & Practices" in t]
    assert len(sec2_pages) == 1
    assert "Attraction & Onboarding" in pages[sec2_pages[0]]
