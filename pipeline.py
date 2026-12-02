"""Shared pipeline: presentation detection, clip isolation, Gemini analysis -> PDF -> cleanup.

Emailing is a separate, user-triggered step (see /send-report in app.py).
"""
from __future__ import annotations

import base64
import json
import logging
import re
import shutil
import subprocess
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import config
from gemini_client import analyze_video, delete_remote_file, detect_presentations
from pdf_report import build_pdf, clean_company, is_available_detail

log = logging.getLogger(__name__)

_SESSION_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_SESSION_TTL_S = 3600


def safe_delete_temp(path: Path | None) -> None:
    """Delete `path` ONLY if it lives directly inside temp/. Never touches anything else."""
    if not path:
        return
    try:
        resolved = Path(path).resolve()
        if resolved.parent != config.TEMP_DIR.resolve():
            log.warning("Refusing to delete non-temp path: %s", resolved)
            return
        resolved.unlink(missing_ok=True)
        log.info("Deleted temp file %s", resolved.name)
    except Exception as exc:  # cleanup must never raise
        log.warning("Could not delete %s: %s", path, exc)


def make_report_id(now: datetime) -> str:
    return f"EHA-{now:%Y%m%d}-{uuid.uuid4().hex[:4].upper()}"


def parse_timestamp_seconds(ts: str | None) -> float | None:
    """Parse 'MM:SS' (including '72:13') or 'HH:MM:SS' into total seconds."""
    raw = str(ts or "").strip()
    if not raw:
        return None
    parts = raw.split(":")
    if len(parts) not in (2, 3):
        return None
    try:
        nums = [float(p.strip()) for p in parts]
    except ValueError:
        return None
    if any(n < 0 for n in nums):
        return None
    if len(nums) == 2:
        return nums[0] * 60.0 + nums[1]
    return nums[0] * 3600.0 + nums[1] * 60.0 + nums[2]


def _find_ffmpeg() -> str | None:
    found = shutil.which("ffmpeg")
    if found:
        return found
    for candidate in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/usr/bin/ffmpeg"):
        if Path(candidate).is_file():
            return candidate
    return None


def slice_video_segment(
    video_path: Path,
    start_time: str,
    end_time: str,
    out_path: Path,
    pad_seconds: float = 2.0,
) -> bool:
    """Physically isolate `[start_time, end_time]` into `out_path` via ffmpeg.

    Returns True when a valid isolated clip was created, or False when ffmpeg is
    unavailable or timestamps cannot be sliced (allowing timestamp-scoped fallback).
    """
    ffmpeg_bin = _find_ffmpeg()
    if not ffmpeg_bin:
        log.info("ffmpeg not found; falling back to timestamp-scoped prompt isolation.")
        return False

    start_s = parse_timestamp_seconds(start_time)
    if start_s is None:
        start_s = 0.0
    end_s = parse_timestamp_seconds(end_time)
    if end_s is not None and end_s <= start_s:
        log.warning("Invalid segment bounds (%s -> %s); skipping physical slice.", start_time, end_time)
        return False

    s_pad = max(0.0, start_s - pad_seconds)
    e_pad = (end_s + pad_seconds) if end_s is not None else None

    # Attempt 1: near-instant stream copy
    cmd_copy = [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{s_pad:.2f}"]
    if e_pad is not None:
        cmd_copy += ["-to", f"{e_pad:.2f}"]
    cmd_copy += ["-i", str(video_path), "-c", "copy", "-avoid_negative_ts", "make_zero", str(out_path)]

    try:
        subprocess.run(cmd_copy, check=True, timeout=120)
        if out_path.is_file() and out_path.stat().st_size > 1024:
            log.info("Sliced segment [%s - %s] -> %s (%.1f MB)", start_time, end_time or "end", out_path.name, out_path.stat().st_size / 1e6)
            return True
    except Exception as exc:
        log.warning("ffmpeg stream-copy slice failed (%s); attempting fast re-encode...", exc)

    # Attempt 2: fast re-encode fallback (handles rare keyframe/codec quirks)
    safe_delete_temp(out_path)
    cmd_enc = [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{s_pad:.2f}"]
    if e_pad is not None:
        cmd_enc += ["-to", f"{e_pad:.2f}"]
    cmd_enc += [
        "-i", str(video_path),
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28",
        "-c:a", "aac", "-b:a", "96k",
        str(out_path),
    ]
    try:
        subprocess.run(cmd_enc, check=True, timeout=240)
        if out_path.is_file() and out_path.stat().st_size > 1024:
            log.info("Re-encoded segment [%s - %s] -> %s", start_time, end_time or "end", out_path.name)
            return True
    except Exception as exc:
        log.warning("ffmpeg re-encode slice failed (%s); falling back to timestamp-scoped prompt.", exc)

    safe_delete_temp(out_path)
    return False


# --- Session staging for multi-presentation review ---------------------------
def cleanup_expired_sessions(max_age_s: int = _SESSION_TTL_S) -> None:
    """Remove any staged `session_*` files in temp/ older than `max_age_s`."""
    now = time.time()
    try:
        for item in config.TEMP_DIR.glob("session_*"):
            try:
                if now - item.stat().st_mtime > max_age_s:
                    safe_delete_temp(item)
            except OSError:
                continue
    except OSError:
        pass


def stage_session_video(temp_upload_path: Path, original_name: str) -> tuple[str, Path]:
    """Move an uploaded temp video into a session-tracked temp path for subsequent batch generation."""
    cleanup_expired_sessions()
    session_id = uuid.uuid4().hex
    ext = Path(original_name).suffix.lower() or temp_upload_path.suffix.lower() or ".mp4"
    staged_video = config.TEMP_DIR / f"session_{session_id}{ext}"
    meta_path = config.TEMP_DIR / f"session_{session_id}.json"

    temp_upload_path.replace(staged_video)
    meta_path.write_text(
        json.dumps(
            {
                "session_id": session_id,
                "video_filename": staged_video.name,
                "original_name": Path(original_name or "video.mp4").name,
                "created_at": time.time(),
            }
        ),
        encoding="utf-8",
    )
    return session_id, staged_video


def resolve_session_video(session_id: str) -> tuple[Path, str]:
    """Resolve `(video_path, original_name)` for a valid staged `session_id`."""
    sid = (session_id or "").strip().lower()
    if not _SESSION_ID_RE.match(sid):
        raise ValueError("Invalid or expired session ID. Please upload the video again.")
    meta_path = config.TEMP_DIR / f"session_{sid}.json"
    if not meta_path.is_file():
        raise ValueError("Upload session expired or was already processed. Please upload the video again.")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    video_path = config.TEMP_DIR / str(meta.get("video_filename") or "")
    if not video_path.is_file():
        safe_delete_temp(meta_path)
        raise ValueError("Staged session video is no longer available. Please upload the video again.")
    return video_path, str(meta.get("original_name") or video_path.name)


def cleanup_session(session_id: str) -> None:
    """Delete both the staged video and metadata JSON for `session_id`."""
    sid = (session_id or "").strip().lower()
    if not _SESSION_ID_RE.match(sid):
        return
    meta_path = config.TEMP_DIR / f"session_{sid}.json"
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            vname = str(meta.get("video_filename") or "")
            if vname:
                safe_delete_temp(config.TEMP_DIR / vname)
        except Exception:
            pass
        safe_delete_temp(meta_path)
    for leftover in config.TEMP_DIR.glob(f"session_{sid}*"):
        safe_delete_temp(leftover)


def run_detect_presentations(video_path: Path, delete_video_after: bool = False) -> dict:
    """Detect all distinct company presentations in `video_path`."""
    gemini_ref: dict = {"name": None}
    try:
        return detect_presentations(Path(video_path), gemini_ref)
    finally:
        delete_remote_file(gemini_ref["name"])
        if delete_video_after:
            safe_delete_temp(Path(video_path))


# --- Report execution (single & independent batch) ---------------------------
def _execute_single_report(
    target_video: Path,
    source_name: str,
    keep_pdf: bool = False,
    focus_hint: str = "",
    isolated_segment: bool = False,
    segment_overrides: dict[str, Any] | None = None,
) -> dict:
    """Core single-company report builder with guaranteed remote/PDF cleanup."""
    gemini_ref: dict = {"name": None}
    pdf_path: Path | None = None
    try:
        analysis = analyze_video(
            Path(target_video),
            gemini_ref,
            focus_hint=focus_hint,
            isolated_segment=isolated_segment,
        )
        comp_info = dict(analysis.get("company_info") or {})

        # Apply explicit user manual overrides or fallback missing metadata from confirmed segment
        if segment_overrides:
            ov_company = str(segment_overrides.get("company_name") or "").strip()
            ov_cat = str(segment_overrides.get("award_category") or "").strip()
            ov_pres = str(segment_overrides.get("presenter_name_and_designation") or "").strip()
            user_edited = bool(segment_overrides.get("user_edited", False))

            if is_available_detail(ov_company) and (user_edited or not is_available_detail(comp_info.get("company_name"))):
                comp_info["company_name"] = ov_company
                analysis["company_name"] = ov_company
            if is_available_detail(ov_cat) and (user_edited or not is_available_detail(comp_info.get("award_category"))):
                comp_info["award_category"] = ov_cat
                analysis["company_category"] = ov_cat
            if is_available_detail(ov_pres) and (user_edited or not is_available_detail(comp_info.get("presenter_name_and_designation"))):
                comp_info["presenter_name_and_designation"] = ov_pres
            analysis["company_info"] = comp_info

        generated_at = datetime.now().astimezone()
        report_id = make_report_id(generated_at)
        pdf_path = build_pdf(analysis, source_name, report_id, generated_at)
        pdf_bytes = pdf_path.read_bytes()
        company = clean_company(comp_info.get("company_name") or analysis.get("company_name", ""))
        category = str(comp_info.get("award_category") or analysis.get("company_category") or "Not mentioned")
        return {
            "analysis": analysis,
            "report_id": report_id,
            "generated_at": generated_at.isoformat(timespec="seconds"),
            "company": company,
            "category": category,
            "pdf_base64": base64.b64encode(pdf_bytes).decode("ascii"),
            "pdf_path": str(pdf_path) if keep_pdf else None,
        }
    finally:
        if pdf_path and not keep_pdf:
            safe_delete_temp(pdf_path)
        delete_remote_file(gemini_ref["name"])


def run_pipeline(video_path: Path, source_name: str, keep_pdf: bool = False, focus_hint: str = "") -> dict:
    """Run analysis + PDF on a *temporary copy* of a video inside temp/.

    The temp video, the PDF (unless keep_pdf) and the Gemini remote file are
    always cleaned up, even if a step fails.
    """
    try:
        return _execute_single_report(
            Path(video_path),
            source_name=source_name,
            keep_pdf=keep_pdf,
            focus_hint=focus_hint,
            isolated_segment=False,
        )
    finally:
        safe_delete_temp(Path(video_path))


def run_batch_pipeline(
    video_path: Path,
    source_name: str,
    segments: list[dict[str, Any]],
    keep_pdfs: bool = False,
    delete_source_temp: bool = True,
) -> list[dict[str, Any]]:
    """Generate strictly independent reports for each selected presentation segment.

    Each presentation is physically sliced into its own temporary clip via ffmpeg
    (or timestamp-scoped if ffmpeg is unavailable) and analysed in a fresh context
    so company data never leaks across reports.
    """
    selected = [s for s in (segments or []) if s.get("include", True)]
    if not selected:
        raise ValueError("Please select at least one presentation to generate a report.")

    src = Path(video_path)
    ext = src.suffix.lower() or ".mp4"
    results: list[dict[str, Any]] = []

    try:
        for idx, seg in enumerate(selected, 1):
            company_name = str(seg.get("company_name") or f"Presentation {idx}").strip()
            presenter = str(seg.get("presenter_name_and_designation") or "").strip()
            award_cat = str(seg.get("award_category") or "").strip()
            start_time = str(seg.get("start_time") or "00:00").strip()
            end_time = str(seg.get("end_time") or "").strip()

            clip_path = config.TEMP_DIR / f"seg_{uuid.uuid4().hex}{ext}"
            sliced = False
            try:
                if start_time or end_time:
                    sliced = slice_video_segment(src, start_time, end_time, clip_path)

                target_video = clip_path if sliced else src
                hint_parts = [company_name]
                if is_available_detail(presenter):
                    hint_parts.append(f"Presenter: {presenter}")
                if is_available_detail(award_cat):
                    hint_parts.append(f"Category: {award_cat}")
                if not sliced and (start_time or end_time):
                    hint_parts.append(f"Session window: {start_time or '00:00'} to {end_time or 'end'}")
                focus_hint = " | ".join(hint_parts)

                log.info(
                    "Batch report %d/%d: %s [%s - %s] (physically_sliced=%s)",
                    idx, len(selected), company_name, start_time, end_time or "end", sliced,
                )
                res = _execute_single_report(
                    target_video,
                    source_name=source_name,
                    keep_pdf=keep_pdfs,
                    focus_hint=focus_hint,
                    isolated_segment=True,
                    segment_overrides=seg,
                )
                res["segment"] = {
                    "index": idx,
                    "company_name": company_name,
                    "start_time": start_time,
                    "end_time": end_time,
                    "physically_sliced": sliced,
                }
                results.append(res)
            finally:
                safe_delete_temp(clip_path)
        return results
    finally:
        if delete_source_temp:
            safe_delete_temp(src)


def run_pipeline_s3(s3_key: str, original_name: str, keep_pdf: bool = False, focus_hint: str = "") -> dict:
    """Download video from S3 to temp, execute pipeline, and ensure S3 cleanup."""
    from s3_client import delete_s3_object, download_s3_to_temp

    ext = Path(original_name).suffix or ".mp4"
    temp_path = config.TEMP_DIR / f"{uuid.uuid4().hex}{ext}"
    try:
        download_s3_to_temp(s3_key, temp_path)
        return run_pipeline(temp_path, original_name, keep_pdf=keep_pdf, focus_hint=focus_hint)
    finally:
        delete_s3_object(s3_key)
