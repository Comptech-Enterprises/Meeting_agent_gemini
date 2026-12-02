"""Synthetic Robustness Test Suite (10 Mandatory Client Edge-Case Scenarios).

Clearly separated from actual judging-session video tests (`EHA_CLIENT_ALIGNMENT_BENCHMARK.md`).
"""
import base64
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import config  # noqa: E402
import pipeline  # noqa: E402
from evidence_validator import validate_and_filter_evidence  # noqa: E402
from gemini_client import normalize_analysis, normalize_detected_presentations, quality_check  # noqa: E402
from pdf_report import build_pdf  # noqa: E402


def _pdf_text(analysis: dict) -> tuple[str, int]:
    fitz = pytest.importorskip("fitz")
    with tempfile.TemporaryDirectory() as d:
        pdf_path = build_pdf(analysis, "synthetic.mp4", "EHA-SYNTH", datetime.now().astimezone(), out_dir=Path(d))
        doc = fitz.open(pdf_path)
        return "\n".join(p.get_text() for p in doc), len(doc)


def test_synthetic_01_single_company_presentation():
    """Case 1: Clean single company presentation -> unnumbered Company Info + 5 numbered sections."""
    a = normalize_analysis({
        "company_info": {
            "company_name": "Desert Bloom Hospitality",
            "award_category": "Best Employee Wellness Initiative",
            "industry": "Hospitality",
            "employee_headcount": "320",
            "year_of_establishment": "2018",
            "presenter_name_and_designation": "Layla Mansoor, Head of People",
        },
        "executive_overview": "Desert Bloom Hospitality introduced on-shift wellness clinics across three hotels.",
        "pillars_analysis": [
            {"pillar_name": "Well-being", "initiatives_and_practices": "Monthly health screenings run on-site for shift staff."}
        ],
        "key_findings_and_impact": {
            "measurable_outcomes": [
                {"metric_name": "Clinic Uptake", "baseline_or_previous": "Not stated", "achieved_result": "78%", "context_and_significance": "250 of 320 staff"}
            ]
        },
        "feedback_and_next_steps": {
            "key_observations": ["On-site shift clinics remove travel barriers."],
            "areas_of_opportunity": ["Night-shift attendance could be tracked separately."],
            "suggested_next_steps": ["Compare uptake between day and night shifts."],
        },
        "conclusion": "On-site clinics reached 78% of staff; tracking night-shift access is the next step.",
        "transcript": "Layla Mansoor: 250 of 320 staff, or 78%, used our on-site wellness clinics.",
    })
    rep = validate_and_filter_evidence(a)
    assert rep["passed"] is True
    assert quality_check(a) == []
    text, _ = _pdf_text(a)
    assert "Desert Bloom Hospitality" in text
    for sec in ("1. Executive Overview", "2. Employee Initiatives & Practices", "3. Key Findings & Impact", "4. Feedback & Next Steps", "5. Conclusion"):
        assert sec in text


def test_synthetic_02_multiple_company_presentations_four_isolated_reports(monkeypatch):
    """Case 2: 4 companies in one uncut recording -> 4 independent PDFs with zero cross-contamination."""
    fitz = pytest.importorskip("fitz")
    companies = ["CompanyOne", "CompanyTwo", "CompanyThree", "CompanyFour"]

    def _fake_analyze(path: Path, ref: dict, focus_hint: str = "", isolated_segment: bool = False) -> dict:
        matched = next(c for c in companies if c in focus_hint)
        idx = companies.index(matched) + 1
        out = normalize_analysis({
            "company_info": {"company_name": matched, "award_category": "HR Team of the Year"},
            "executive_overview": f"{matched} overview marker_{idx}01.",
            "pillars_analysis": [{"pillar_name": "Culture", "initiatives_and_practices": f"{matched} culture practice."}],
            "key_findings_and_impact": {"measurable_outcomes": [{"metric_name": "Score", "achieved_result": f"{idx}9%"}]},
            "feedback_and_next_steps": {
                "key_observations": ["Clear practice."], "areas_of_opportunity": ["Expand tracking."], "suggested_next_steps": ["Review quarterly."]
            },
            "conclusion": f"{matched} closing summary.",
            "transcript": f"{matched} achieved {idx}9%.",
        })
        if isolated_segment:
            out["multiple_presentations_detected"] = ""
        return out

    monkeypatch.setattr(pipeline, "analyze_video", _fake_analyze)
    monkeypatch.setattr(pipeline, "slice_video_segment", lambda *a, **kw: False)

    dummy = config.TEMP_DIR / "synth_four.mp4"
    dummy.write_bytes(b"fakevideo")
    segs = [{"include": True, "company_name": c, "start_time": f"0{i}:00", "end_time": f"0{i+1}:00"} for i, c in enumerate(companies)]
    results = pipeline.run_batch_pipeline(dummy, "synth_four.mp4", segs)
    assert len(results) == 4
    for i, res in enumerate(results):
        target = companies[i]
        pdf_txt = "\n".join(p.get_text() for p in fitz.open(stream=base64.b64decode(res["pdf_base64"]), filetype="pdf"))
        assert target in pdf_txt
        for other in companies:
            if other != target:
                assert other not in pdf_txt


def test_synthetic_03_presentation_without_identifiable_award_category():
    """Case 3: Unidentified award category -> omitted from Company Info block, falls back to all 6 pillars."""
    assert config.get_applicable_pillars("Not mentioned") == config.EHA_LIFECYCLE_PILLARS
    a = normalize_analysis({
        "company_info": {"company_name": "Gulf Horizon Tech", "award_category": "Not mentioned"},
        "executive_overview": "Gulf Horizon Tech shared its internal mentoring programme.",
        "pillars_analysis": [{"pillar_name": "Learning & Growth", "initiatives_and_practices": "Peer mentoring runs monthly."}],
        "feedback_and_next_steps": {"key_observations": ["Obs"], "areas_of_opportunity": ["Opp"], "suggested_next_steps": ["Step"]},
        "conclusion": "Peer mentoring is active across engineering teams.",
    })
    text, _ = _pdf_text(a)
    assert "Gulf Horizon Tech" in text
    assert "Not mentioned" not in text


def test_synthetic_04_incomplete_company_information_omits_missing_fields():
    """Case 4: Missing headcount, year, and industry -> omitted cleanly rather than guessing or printing placeholders."""
    a = normalize_analysis({
        "company_info": {
            "company_name": "HR Minds UAE",
            "award_category": "Best Community Impact Initiative",
            "industry": "Not specified",
            "employee_headcount": "Not specified",
            "year_of_establishment": "Not specified",
            "presenter_name_and_designation": "Aadhi Ahamed, Founder",
        },
        "executive_overview": "HR Minds UAE shared its community mentorship work.",
        "pillars_analysis": [{"pillar_name": "Culture", "initiatives_and_practices": "Volunteer mentors coach jobseekers."}],
        "feedback_and_next_steps": {"key_observations": ["Obs"], "areas_of_opportunity": ["Opp"], "suggested_next_steps": ["Step"]},
        "conclusion": "Volunteer mentoring supports UAE jobseekers.",
    })
    text, _ = _pdf_text(a)
    assert "HR Minds UAE" in text
    assert "Aadhi Ahamed, Founder" in text
    assert "Not specified" not in text
    assert "YEAR ESTABLISHED" not in text
    assert "EMPLOYEE HEADCOUNT" not in text


def test_synthetic_05_conflicting_numerical_statements_flagged():
    """Case 5: Conflicting numerical statements in presentation -> explicitly flagged by validator."""
    a = normalize_analysis({
        "company_info": {"company_name": "Conflict Metrics Co"},
        "executive_overview": "Overview.",
        "pillars_analysis": [{"pillar_name": "Retention & Exit", "initiatives_and_practices": "Exit interviews conducted."}],
        "key_findings_and_impact": {
            "measurable_outcomes": [
                {"metric_name": "Annual Retention Rate (2026)", "achieved_result": "92%", "context_and_significance": "YTD 2026 slide 4"},
                {"metric_name": "Annual Retention Rate (YTD)", "achieved_result": "84%", "context_and_significance": "YTD 2026 spoken Q&A"},
            ]
        },
        "feedback_and_next_steps": {"key_observations": ["Obs"], "areas_of_opportunity": ["Opp"], "suggested_next_steps": ["Step"]},
        "conclusion": "Conclusion.",
        "transcript": "Slide says 92% YTD 2026, speaker says 84% YTD 2026.",
    })
    rep = validate_and_filter_evidence(a)
    assert rep["passed"] is False
    assert any("conflicting figures" in w.lower() for w in rep["warnings"])


def test_synthetic_06_no_measurable_outcomes_clean_rendering():
    """Case 6: Qualitative-only presentation with zero quantitative metrics -> renders cleanly without empty table."""
    a = normalize_analysis({
        "company_info": {"company_name": "Artisan Collective"},
        "executive_overview": "Artisan Collective shared qualitative employee stories.",
        "pillars_analysis": [{"pillar_name": "Culture", "initiatives_and_practices": "Weekly open town halls."}],
        "key_findings_and_impact": {
            "measurable_outcomes": [],
            "survey_and_qualitative_feedback": "Employees described stronger cross-team trust in video testimonials.",
        },
        "feedback_and_next_steps": {"key_observations": ["Obs"], "areas_of_opportunity": ["Opp"], "suggested_next_steps": ["Step"]},
        "conclusion": "Qualitative feedback is positive; adding simple pulse tracking is the next step.",
    })
    text, _ = _pdf_text(a)
    assert "3. Key Findings & Impact" in text
    assert "Employee Survey Results & Feedback" in text
    assert "Reported Outcomes & Comparative Figures" not in text


def test_synthetic_07_extensive_initiatives_with_limited_qa():
    """Case 7: All 6 pillars richly populated with minimal Q&A -> multi-page PDF without orphaned headings."""
    para = (
        "Department leads run bi-weekly practical workshops, peer shadowing sessions, and structured feedback "
        "check-ins for team members across Dubai and Abu Dhabi offices."
    )
    a = normalize_analysis({
        "company_info": {"company_name": "Oasis Retail Group", "award_category": "Best Company to Work For – Large"},
        "executive_overview": f"{para}\n\nNo extended Q&A questions followed the presentation.",
        "pillars_analysis": [{"pillar_name": p, "initiatives_and_practices": f"{para} {para}"} for p in config.EHA_LIFECYCLE_PILLARS],
        "key_findings_and_impact": {"measurable_outcomes": [{"metric_name": "Workshop Attendance", "achieved_result": "91%"}]},
        "feedback_and_next_steps": {"key_observations": ["Obs"], "areas_of_opportunity": ["Opp"], "suggested_next_steps": ["Step"]},
        "conclusion": "All six lifecycle pillars are active across both offices.",
        "transcript": "Speaker covered all six pillars and 91% attendance.",
    })
    text, page_count = _pdf_text(a)
    assert page_count >= 2
    for p in config.EHA_LIFECYCLE_PILLARS:
        assert p in text


def test_synthetic_08_qa_containing_key_facts_absent_from_slides():
    """Case 8: Key turnover/headcount figures disclosed exclusively during Q&A (`source_type: 'qa'`)."""
    a = normalize_analysis({
        "company_info": {"company_name": "Marina Advisory"},
        "executive_overview": "Marina Advisory presented its onboarding model; Q&A covered attrition specifics.",
        "pillars_analysis": [{"pillar_name": "Retention & Exit", "initiatives_and_practices": "Managers hold 60-day stay conversations."}],
        "key_findings_and_impact": {
            "measurable_outcomes": [
                {"metric_name": "Voluntary Departures", "baseline_or_previous": "Not stated", "achieved_result": "3 employees", "context_and_significance": "Shared during Q&A discussion."}
            ]
        },
        "feedback_and_next_steps": {"key_observations": ["Obs"], "areas_of_opportunity": ["Opp"], "suggested_next_steps": ["Step"]},
        "conclusion": "Three voluntary departures were discussed during Q&A.",
        "evidence_records": [
            {
                "claim": "3 voluntary employee departures",
                "source_type": "qa",
                "source_timestamp": "21:15",
                "evidence": "Q&A response: Only 3 employees left voluntarily this year.",
                "confidence": 0.95,
                "verification_status": "supported",
                "report_section": "Key Findings & Impact",
            }
        ],
        "transcript": "Presenter in Q&A: Only 3 employees left voluntarily this year.",
    })
    rep = validate_and_filter_evidence(a)
    assert rep["passed"] is True
    assert rep["stats"]["source_breakdown"].get("qa") == 1


def test_synthetic_09_single_pillar_category_covering_multiple_pillars():
    """Case 9: Category mapped to 1 pillar ('Best Use of Social Media for Hiring') covering 4 pillars in practice."""
    assert config.get_applicable_pillars("Best Use of Social Media for Hiring") == ["Attraction & Onboarding"]
    covered = ["Attraction & Onboarding", "Learning & Growth", "Culture", "Retention & Exit"]
    a = normalize_analysis({
        "company_info": {"company_name": "ScaleUp Fintech", "award_category": "Best Use of Social Media for Hiring"},
        "executive_overview": "ScaleUp Fintech connected hiring trials with onboarding, learning, culture, and retention.",
        "pillars_analysis": [{"pillar_name": p, "initiatives_and_practices": f"Active initiative under {p}."} for p in covered],
        "feedback_and_next_steps": {"key_observations": ["Obs"], "areas_of_opportunity": ["Opp"], "suggested_next_steps": ["Step"]},
        "conclusion": "Hiring trials link directly into onboarding and early retention.",
    })
    text, _ = _pdf_text(a)
    for p in covered:
        assert p in text
    assert "Well-being" not in text  # Unaddressed pillars are still omitted


def test_synthetic_10_multiple_presenters_same_company():
    """Case 10: Multiple co-presenters from the same company -> 1 single company entry, full names preserved in PDF."""
    det = normalize_detected_presentations({
        "presentations": [
            {
                "company_name": "Livrichy Real Estate",
                "presenter_name_and_designation": "Sevil Ryshatova, HR Director; Eugen-Iulian Serban, Secondary Head of Sales; Ahmed Al Maktoum, Operations Lead",
                "award_category": "Best Company to Work For – Small",
                "start_time": "00:00",
                "end_time": "26:33",
                "includes_qa": True,
                "confidence": 0.97,
            }
        ]
    })
    assert len(det["presentations"]) == 1
    assert det["needs_manual_review"] is False

    a = normalize_analysis({
        "company_info": {
            "company_name": "Livrichy Real Estate",
            "award_category": "Best Company to Work For – Small",
            "presenter_name_and_designation": det["presentations"][0]["presenter_name_and_designation"],
        },
        "executive_overview": "Three leaders co-presented Livrichy Real Estate's people practices.",
        "pillars_analysis": [{"pillar_name": "Leadership & Strategy", "initiatives_and_practices": "Joint HR and sales leadership."}],
        "feedback_and_next_steps": {"key_observations": ["Obs"], "areas_of_opportunity": ["Opp"], "suggested_next_steps": ["Step"]},
        "conclusion": "Leadership collaboration is evident across teams.",
    })
    text, _ = _pdf_text(a)
    normalized_ws = " ".join(text.split())
    assert "Ahmed Al Maktoum, Operations Lead" in normalized_ws
