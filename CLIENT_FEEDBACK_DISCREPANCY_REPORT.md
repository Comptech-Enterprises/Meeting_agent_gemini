# Client Feedback Alignment & Discrepancy Report

**Application:** Employee Happiness Awards (EHA) Insights & Analysis Report Generator  
**Audit Date:** 3 December 2026  
**Scope:** Full static code review + live end-to-end processing of all 3 judging-session recordings (`Livrichy_Real_Estate.mp4`, `Adirondack_Studios_Middle_East.mp4`, `HR_Minds_UAE.mp4` → 7 independent company reports) against all attached client feedback documents.

---

## 1. Executive Summary

The application's core 5-section report structure, EHA yellow (`#F7DD08`) PDF branding, multi-presentation segmentation, `ffmpeg` clip isolation, and zero cross-company contamination are working well across all 3 recordings. However, **9 concrete discrepancies** were identified across the web UI, emailer, PDF labels, category-to-pillar configuration, evidence validator, and live model outputs.

| Video Recording | Detected Segments | Reports Generated | Pages | Quality / Verification Warnings |
|---|---|---|---:|---|
| `Livrichy_Real_Estate.mp4` (133.7 MB) | 1 (`03:20–25:48`) | `Livrichy Real Estate` | 5 | 3 quality warnings, 2 verification warnings |
| `Adirondack_Studios_Middle_East.mp4` (232.8 MB) | 2 (`05:16–30:20`, `30:46–52:43`) | `Adirondack Studios Middle East`, `eSanad` | 4, 3 | 0 |
| `HR_Minds_UAE.mp4` (341.6 MB) | 4 (`03:46–12:00`, `12:03–27:34`, `27:37–50:49`, `50:52–72:06`) | `HR Minds UAE`, `Pine Labs`, `Air Arabia`, `West Zone Group / Immersive Experiences (IEX)` | 3, 4, 4, 4 | 3 quality warnings, 2 verification warnings |

---

## 2. Detailed Discrepancy Register

### D1. `Report ID` Still Exposed in Company-Facing Web UI, Transcript Header & Email Body
- **Severity:** High
- **Where Observed:**
  - `static/index.html` (line 187): `<span id="r-id" class="badge"></span>` rendered in `.report-head-actions`.
  - `static/app.js` (line 292, 496, 215): populates `Report ID` in the report header, Recent Reports list, and `.txt` transcript header.
  - `emailer.py` (lines 35, 44): includes `Report ID: {report_id}` in the company-facing email body.
- **Client Feedback Violated:**
  - **Section 1 — Header & Company Information:** *"Video Duration, Language and Report ID are not necessary for a company-facing report."*
  - **Section 1 — Header & Company Information:** *"Our logo is currently not included anywhere in the document. Can we please have it included at the top right as part of the header?"* (In the web report header, the `Report ID` badge occupied the top-right slot instead of the EHA logo.)

### D2. Client-Side 360p Compression (`compressVideoTo360p`) Strips Audio & Stalls Uploads + Unwired `agentic-toggle`
- **Severity:** High
- **Where Observed:**
  - `static/index.html` (lines 71–87): `#compress-toggle` (checked by default) and `#agentic-toggle` ("Detailed slide review").
  - `static/app.js` (lines 874–989, 1305–1326): `compressVideoTo360p()` captures `canvas.captureStream(8)` with `video.muted = true` (zero audio tracks), stalling >60s videos for 15 seconds before timing out and silently stripping all spoken audio on shorter clips (>20 MB). `#agentic-toggle` is not wired to any backend parameter.
- **Client Feedback Violated:**
  - **General Guidelines & Accuracy / Validation:** *"All factual information, figures and findings should be based solely on what was shared through the presentation slides, verbal presentation and jury Q&A."* Stripping audio removes the verbal presentation and Q&A.

### D3. Multi-Presentation Detection Bypassed When S3 Direct Upload Is Enabled
- **Severity:** Medium
- **Where Observed:**
  - `static/app.js` (line 1336): `if (useMultiDetect && !(cfg && cfg.s3_enabled))` skips `/detect-s3-presentations` whenever S3 is enabled, even though `app.py` (lines 364–416) already implements `/detect-s3-presentations`.
- **Client Feedback Violated:**
  - **Adirondack Studios Middle East — Specific Corrections & Feedback (Section 2 & Overall Feedback):** *"This highlights the need to manually trim and separate each company's presentation and jury discussion before processing, unless the system can reliably identify and separate individual judging sessions."*

### D4. Category-to-Pillar Mapping Differences in `eha_categories.json`
- **Severity:** Medium
- **Where Observed:**
  - `eha_categories.json`:
    1. `Most Supportive ‘Return to Work’ Program` (lines 40–49) omits **`Retention & Exit`**.
    2. `Excellence in Emiratization (New Category)` (lines 248–257) omits **`Retention & Exit`**.
    3. `Best Use of Social Media for Hiring` and `Best Use of Technology to Engage Employees` exist only in `aliases` (lines 394–405), so they are omitted from `{CATEGORY_PILLAR_GUIDANCE}` in `gemini_client.py`.
- **Client Feedback Violated:**
  - **Suggested Award Category-to-Pillar Mapping:** Client table specifies `Retention & Exit` for both *Most Supportive Return to Work Program* and *Excellence in Emiratization*, and lists *Best Use of Social Media for Hiring* (`Attraction & Onboarding`) and *Best Use of Technology to Engage Employees* (`Culture`) as official categories.

### D5. Company Information Field Labels & Header Casing Drift
- **Severity:** Low
- **Where Observed:**
  - `pdf_report.py` (line 191): renders `"EHA | INSIGHTS & ANALYSIS REPORT"` in all-caps instead of `"EHA | Insights & Analysis Report"`.
  - `pdf_report.py` (lines 507, 509) & `static/app.js` (lines 319–320): use `"Year Established"` and `"Presenter & Designation"` / `"Presenter"` instead of `"Year of Establishment"` and `"Presenter Name & Designation"`.
- **Client Feedback Violated:**
  - **Section 1 — Header & Company Information:** Exact field names `Year of Establishment`, `Presenter Name & Designation`, and header `EHA | Insights & Analysis Report`.

### D6. Live Report — `Adirondack Studios Middle East`: `>300%` Intensifier & `Industry` Phrasing
- **Severity:** Medium
- **Where Observed:**
  - `Adirondack_Studios_Middle_East__1_Adirondack_Studios_Middle_East.json` (`key_findings_and_impact.measurable_outcomes`): `"Business Growth"` has `achieved_result: ">300% over 3 years"`.
  - `company_info.industry`: `"Themed Entertainment & Fabrication"` (client feedback specifies `"Themed Entertainment & Construction/Fabrication"`).
- **Client Feedback Violated:**
  - **Accuracy of the report against the original presentation (Important corrections):** *"The presentation mentions 300% business growth over three years. The report changes this to revenue growth of over 300%. Neither the revenue classification nor the additional 'over' is supported by Slide 8."* Adding `>` introduces the same unsupported `"over"` modifier.

### D7. Live Report — `Livrichy Real Estate`: Residual Trailing `', [verb]-ing'` AI-Slop Clauses
- **Severity:** Low
- **Where Observed:**
  - `Livrichy_Real_Estate__1_Livrichy_Real_Estate.json`: `quality_warnings` flagged `Trailing ', [verb]-ing' AI-slop clauses found (2x): leaving, providing` even after Pass-2 polish.
- **Client Feedback Violated:**
  - **Section 8 — Language & Tone:** *"The content currently feels heavily AI-generated in certain sections. Please use simpler, more natural and professional language..."*

### D8. `evidence_validator.py`: False-Positive Grounding Warnings on Word-Numbers & Shorthand (`130K+`, `0`, `one`, `no`)
- **Severity:** Medium
- **Where Observed:**
  - `HR_Minds_UAE__1_HR_Minds_UAE.json`: `Numerical grounding warning: 'LinkedIn Community Followers' achieved_result '130K+ (also reported as 133K+)' has number(s) ['130', '133'] not found verbatim in transcript/evidence.` (because transcript wrote `130,000` / `133,000`).
  - `HR_Minds_UAE__4_West_Zone_Group_Immersive_Experiences_IE.json`: `Baseline grounding warning: ... '0 retained employees' has number(s) ['0'] not found in transcript/evidence.` (because transcript said `"no retained employees"` / `"zero"`).
- **Client Feedback Violated:**
  - **Accuracy & Validation / Key Findings & Impact:** False-positive warnings clutter validation when spoken words (`zero`, `no`, `one`) or `130K` ↔ `130,000` shorthand match the transcript.

### D9. `quality_check()` False Positive on `"academy"` in `Pine Labs`
- **Severity:** Low
- **Where Observed:**
  - `HR_Minds_UAE__2_Pine_Labs.json`: `Suggested next step may propose a new programme ('academy'): Track quarterly voluntary turnover among Credit+ staff to link learning academy usage with long-term retention.`
  - Pine Labs *already has* a learning academy (`Credit+` / learning academy); the next step was building on an existing programme, not proposing a new one.
- **Client Feedback Violated:**
  - **Section 6 — Feedback & Next Steps:** Suggestions should build on existing initiatives; `quality_check()` should only flag proposing a *new* academy (`launch/create/introduce/establish a new ...`), not referencing an existing one.
