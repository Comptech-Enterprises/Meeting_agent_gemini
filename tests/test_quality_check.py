"""Unit tests for EHA output quality_check (warnings only)."""
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from gemini_client import normalize_analysis, quality_check  # noqa: E402


def _clean_analysis() -> dict:
    return normalize_analysis({
        "company_info": {"company_name": "Meridian Craft Studios"},
        "executive_overview": "Meridian Craft Studios shared its onboarding, training and flexible working practices.",
        "pillars_analysis": [
            {"pillar_name": "Attraction & Onboarding",
             "initiatives_and_practices": "New starters complete a two-week onboarding programme without project tasks."},
        ],
        "key_findings_and_impact": {
            "measurable_outcomes": [
                {"metric_name": "Business Growth", "baseline_or_previous": "Not stated",
                 "achieved_result": "300%", "context_and_significance": "As reported by the organisation."},
            ],
            "survey_and_qualitative_feedback": "eNPS of 62.",
            "progress_against_objectives": "Retention rose from 95% to 98%.",
        },
        "feedback_and_next_steps": {
            "key_observations": ["Structured onboarding supports early adjustment."],
            "areas_of_opportunity": ["Onboarding feedback could be gathered at more checkpoints."],
            "suggested_next_steps": [
                "Gather new-starter feedback at the end of week one and week two.",
                "Track progression through the existing CPD and competency grading framework.",
            ],
        },
        "conclusion": "The organisation shows practical people practices and steady retention.",
        "transcript": "Presenter: We saw 300% business growth. Jury member: We commend your onboarding.",
    })


def test_clean_analysis_has_no_warnings():
    # Transcript contains "Jury" and "commend" — should NOT trigger warnings.
    assert quality_check(_clean_analysis()) == []


def test_flags_jury_buzzwords_revenue_and_new_programme():
    bad = _clean_analysis()
    bad["executive_overview"] = "The jury commended this exemplary, transformative sanctuary."
    bad["key_findings_and_impact"]["measurable_outcomes"][0]["metric_name"] = "Revenue Growth"
    bad["feedback_and_next_steps"]["areas_of_opportunity"] = []
    bad["feedback_and_next_steps"]["suggested_next_steps"] = [
        "Launch a new Artisan Academy.",
        "Step 2", "Step 3", "Step 4", "Step 5", "Step 6",
    ]
    warnings = quality_check(bad)
    joined = "\n".join(warnings).lower()
    assert "jury" in joined
    assert "exemplary" in joined and "transformative" in joined and "sanctuary" in joined
    assert "revenue" in joined
    assert "areas_of_opportunity" in joined
    assert "too many suggested_next_steps" in joined
    assert "academy" in joined


def test_flags_livrichy_ai_tells_repetition_us_spelling_and_upbeat_closer():
    bad = _clean_analysis()
    bad["executive_overview"] = (
        "Furthermore, this centered around structured onboarding and structured reviews. "
        "It used enhanced tools to contextualise structured training and structured feedback "
        "alongside structured coaching."
    )
    bad["conclusion"] = "These steps will support sustained performance as the firm expands further."
    warnings = quality_check(bad)
    joined = "\n".join(warnings).lower()
    assert "enhanced" in joined
    assert "furthermore" in joined
    assert "contextualise" in joined
    assert "'structured' repeated" in joined
    assert "centered" in joined
    assert "generic upbeat closer" in joined
