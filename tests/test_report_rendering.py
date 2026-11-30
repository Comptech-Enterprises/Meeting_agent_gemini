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
                     "Areas of Opportunity", "Suggested Next Steps"]:
        assert expected in text, expected
    for banned in ["Jury", "Judging", "AI-Generated", "Supporting Evidence", "2. Executive Overview", "6. Conclusion"]:
        assert banned not in text, banned
