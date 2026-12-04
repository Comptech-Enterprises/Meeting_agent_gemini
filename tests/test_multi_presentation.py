"""Level A & Level B tests for external category config, ffmpeg slicing, batch isolation, and FastAPI endpoints."""
import base64
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import app as fastapi_app  # noqa: E402
import config  # noqa: E402
import pipeline  # noqa: E402
from gemini_client import normalize_analysis, normalize_detected_presentations  # noqa: E402


def test_external_category_json_reload_without_code_changes():
    """Verify category-to-pillar mapping updates dynamically from JSON without touching Python code."""
    # Verify client-specified aliases work out of the box
    assert config.get_applicable_pillars("Best Use of Social Media for Hiring") == ["Attraction & Onboarding"]
    assert config.get_applicable_pillars("Best Use of Technology to Engage Employees") == ["Culture"]

    orig_data = json.loads(config.EHA_CATEGORIES_FILE.read_text(encoding="utf-8"))
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tmp:
            modified = json.loads(json.dumps(orig_data))
            modified["categories"].append({
                "id": 26,
                "name": "Best Hybrid Engineering Culture",
                "pillars": ["Well-being", "Culture", "Learning & Growth"],
                "desc": "Dynamic test category",
            })
            json.dump(modified, tmp)
            tmp_path = Path(tmp.name)

        config.reload_category_config(tmp_path)
        assert len(config.EHA_CONFIRMED_CATEGORIES) == 26
        assert config.get_applicable_pillars("Best Hybrid Engineering Culture") == [
            "Well-being", "Culture", "Learning & Growth",
        ]
    finally:
        config.reload_category_config(config.EHA_CATEGORIES_FILE)
        Path(tmp_path).unlink(missing_ok=True)
    assert len(config.EHA_CONFIRMED_CATEGORIES) == 25


def test_parse_timestamp_seconds_and_detection_normalization():
    assert pipeline.parse_timestamp_seconds("00:00") == 0.0
    assert pipeline.parse_timestamp_seconds("30:22") == 1822.0
    assert pipeline.parse_timestamp_seconds("72:13") == 4333.0
    assert pipeline.parse_timestamp_seconds("01:12:13") == 4333.0
    assert pipeline.parse_timestamp_seconds("") is None
    assert pipeline.parse_timestamp_seconds("invalid") is None

    single_ok = normalize_detected_presentations({
        "presentations": [
            {"company_name": "Livrichy Real Estate", "start_time": "00:00", "end_time": "26:33", "confidence": 0.95}
        ],
        "total_duration": "30:47",
    })
    assert single_ok["needs_manual_review"] is False

    single_low = normalize_detected_presentations({
        "presentations": [
            {"company_name": "Unclear Co", "start_time": "00:00", "end_time": "12:00", "confidence": 0.65}
        ],
    })
    assert single_low["needs_manual_review"] is True

    multi = normalize_detected_presentations({
        "presentations": [
            {"company_name": "Adirondack Studios", "start_time": "00:00", "end_time": "30:22", "confidence": 0.96},
            {"company_name": "eSanad", "start_time": "30:22", "end_time": "57:12", "confidence": 0.94},
        ],
    })
    assert multi["needs_manual_review"] is True
    assert len(multi["presentations"]) == 2


def test_ffmpeg_slice_video_segment_real_clip():
    ffmpeg_bin = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
    if not Path(ffmpeg_bin).exists():
        pytest.skip("ffmpeg not installed on host")

    src_clip = config.TEMP_DIR / "test_src_synth.mp4"
    out_clip = config.TEMP_DIR / "test_out_slice.mp4"
    try:
        subprocess.run(
            [
                ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=black:s=320x240:d=8",
                "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono",
                "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                str(src_clip),
            ],
            check=True,
        )
        ok = pipeline.slice_video_segment(src_clip, "00:02", "00:05", out_clip, pad_seconds=0.5)
        assert ok is True
        assert out_clip.is_file() and out_clip.stat().st_size > 1024
    finally:
        pipeline.safe_delete_temp(src_clip)
        pipeline.safe_delete_temp(out_clip)


def test_batch_pipeline_strict_cross_company_isolation_and_api_integration(monkeypatch):
    fitz = pytest.importorskip("fitz")

    def _fake_detect(video_path: Path, ref: dict) -> dict:
        return normalize_detected_presentations({
            "presentations": [
                {
                    "company_name": "Alpha Logistics UAE",
                    "presenter_name_and_designation": "Nadia Noor, HR Head",
                    "award_category": "Best Retention Initiative",
                    "start_time": "00:00",
                    "end_time": "14:20",
                    "includes_qa": True,
                    "confidence": 0.95,
                },
                {
                    "company_name": "Beta Healthcare Group",
                    "presenter_name_and_designation": "Omar Zaid, People Director",
                    "award_category": "Best L&D Strategy",
                    "start_time": "14:20",
                    "end_time": "29:10",
                    "includes_qa": True,
                    "confidence": 0.93,
                },
            ],
            "total_duration": "29:10",
            "notes": "Two distinct company sessions.",
        })

    def _fake_analyze(path: Path, ref: dict, focus_hint: str = "", isolated_segment: bool = False) -> dict:
        is_alpha = "Alpha" in focus_hint or "Renamed Alpha" in focus_hint
        cname = "Alpha Logistics UAE" if is_alpha else "Beta Healthcare Group"
        metric_val = "94.2%" if is_alpha else "71.8%"
        unique_token = "ALPHATOKEN942" if is_alpha else "BETATOKEN718"
        raw = {
            "company_info": {
                "company_name": cname,
                "award_category": "Best Retention Initiative" if is_alpha else "Best L&D Strategy",
                "industry": "Logistics" if is_alpha else "Healthcare",
                "employee_headcount": "210" if is_alpha else "480",
            },
            "multiple_presentations_detected": "Should be cleared when isolated_segment=True",
            "executive_overview": f"{cname} presented its {unique_token} workforce programme.",
            "pillars_analysis": [
                {
                    "pillar_name": "Retention & Exit" if is_alpha else "Learning & Growth",
                    "initiatives_and_practices": f"{cname} runs {unique_token} workshops.",
                }
            ],
            "key_findings_and_impact": {
                "measurable_outcomes": [
                    {
                        "metric_name": "Programme Completion",
                        "baseline_or_previous": "Not stated",
                        "achieved_result": metric_val,
                        "context_and_significance": f"Reported by {cname}.",
                    }
                ]
            },
            "feedback_and_next_steps": {
                "key_observations": [f"{cname} tracks completion closely."],
                "areas_of_opportunity": ["Gather follow-up survey comments."],
                "suggested_next_steps": ["Review cohort feedback each quarter."],
            },
            "conclusion": f"{cname} reported {metric_val} completion; quarterly reviews are the next step.",
            "transcript": f"Presenter ({cname}): Our completion rate reached {metric_val} ({unique_token}).",
        }
        out = normalize_analysis(raw)
        if isolated_segment:
            out["multiple_presentations_detected"] = ""
        return out

    monkeypatch.setattr(pipeline, "detect_presentations", _fake_detect)
    monkeypatch.setattr(pipeline, "analyze_video", _fake_analyze)
    monkeypatch.setattr(pipeline, "slice_video_segment", lambda *a, **kw: False)

    client = TestClient(fastapi_app.app)

    # 1. Check /app-config exposes categories from eha_categories.json
    cfg_res = client.get("/app-config")
    assert cfg_res.status_code == 200
    assert len(cfg_res.json()["categories"]) == 25

    # 2. Upload uncut recording to /detect-presentations
    det_res = client.post(
        "/detect-presentations",
        files={"file": ("uncut_session.mp4", b"\x00\x00\x00\x18ftypmp42fakevideobytes", "video/mp4")},
    )
    assert det_res.status_code == 200
    det_json = det_res.json()
    assert det_json["status"] == "success"
    assert det_json["needs_manual_review"] is True
    assert len(det_json["presentations"]) == 2
    session_id = det_json["session_id"]

    # 3. User edits Company 1's name manually & submits /generate-batch-reports
    segments = det_json["presentations"]
    segments[0]["company_name"] = "Renamed Alpha Logistics"
    segments[0]["user_edited"] = True

    batch_res = client.post(
        "/generate-batch-reports",
        json={"session_id": session_id, "segments": segments},
    )
    assert batch_res.status_code == 200
    batch_json = batch_res.json()
    assert batch_json["status"] == "success"
    assert batch_json["count"] == 2
    r_alpha, r_beta = batch_json["reports"]

    # Manual user override applied to Company 1
    assert r_alpha["company"] == "Renamed Alpha Logistics"
    assert r_beta["company"] == "Beta Healthcare Group"
    assert r_alpha["multiple_presentations_detected"] == ""
    assert r_beta["multiple_presentations_detected"] == ""

    # Inspect actual PDF text of both generated reports for zero cross-contamination
    pdf_alpha_text = "\n".join(p.get_text() for p in fitz.open(stream=base64.b64decode(r_alpha["pdf_base64"]), filetype="pdf"))
    pdf_beta_text = "\n".join(p.get_text() for p in fitz.open(stream=base64.b64decode(r_beta["pdf_base64"]), filetype="pdf"))

    assert "ALPHATOKEN942" in pdf_alpha_text and "94.2%" in pdf_alpha_text
    assert "BETATOKEN718" not in pdf_alpha_text and "Beta Healthcare" not in pdf_alpha_text

    assert "BETATOKEN718" in pdf_beta_text and "71.8%" in pdf_beta_text
    assert "ALPHATOKEN942" not in pdf_beta_text and "Alpha Logistics" not in pdf_beta_text

    # Session temp files were cleaned up after batch completion
    assert list(config.TEMP_DIR.glob(f"session_{session_id}*")) == []
