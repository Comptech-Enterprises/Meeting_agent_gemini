"""Generate the official EHA (Employee Happiness Awards) Insights & Analysis Report with fpdf2.

An unnumbered Company Information block, followed by 5 numbered sections:
1. Executive Overview
2. Employee Initiatives & Practices (Pillar-wise analysis)
3. Key Findings & Impact (Measurable outcomes table, survey results, progress)
4. Feedback & Next Steps (Key observations, areas of opportunity, suggested next steps)
5. Conclusion
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from fpdf import FPDF
from fpdf.fonts import FontFace

import config

log = logging.getLogger(__name__)

# Official EHA Palette
CHARCOAL = (30, 41, 59)     # #1E293B
OFFWHITE = (248, 250, 252)  # #F8FAFC
EHA_YELLOW = (247, 221, 8)       # #F7DD08 official EHA yellow (sampled from the logo)
EHA_YELLOW_BG = (254, 249, 219)  # #FEF9DB light yellow tint for badges
ROW_ALT = (248, 250, 252)        # #F8FAFC zebra row for tables
MUTED = (100, 116, 139)     # #64748B
LINE = (226, 232, 240)      # #E2E8F0
SLATE_LIGHT = (203, 213, 225)
SLATE_HEADER = (241, 245, 249)

_LATIN1_MAP = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "-", "\u2026": "...", "\u00a0": " ", "\u20b9": "Rs.",
})


_UNAVAILABLE_DETAIL_VALUES = {
    "", "not specified", "not mentioned", "not mentioned in the video",
    "not mentioned in the video.", "not stated", "unknown", "n/a", "none",
}


def is_available_detail(value: Any) -> bool:
    """Return True when a Company Information field contains a real value rather than an unavailable placeholder."""
    return str(value or "").strip().lower() not in _UNAVAILABLE_DETAIL_VALUES


def clean_company(name: str) -> str:
    """Strip an 'Implied:' prefix and fall back to a generic title."""
    name = re.sub(r"^\s*implied\s*:\s*", "", name or "", flags=re.IGNORECASE).strip()
    if not name or name.lower().startswith("not mentioned"):
        return "Employee Happiness Awards Report"
    return name


class ReportPDF(FPDF):
    def __init__(self) -> None:
        super().__init__(format="A4")
        self.family = "Helvetica"
        self.unicode = False
        self._setup_fonts()
        self.set_auto_page_break(auto=True, margin=20)
        self.set_margins(20, 20, 20)
        self.alias_nb_pages()

    def _setup_fonts(self) -> None:
        """Bundled Noto -> Windows Arial -> core Helvetica (Latin-1 sanitised)."""
        candidates = [
            (config.FONTS_DIR / "NotoSans-Regular.ttf", config.FONTS_DIR / "NotoSans-Bold.ttf",
             [(config.FONTS_DIR / "NotoSansDevanagari-Regular.ttf",
               config.FONTS_DIR / "NotoSansDevanagari-Bold.ttf")]),
            (Path(r"C:\Windows\Fonts\arial.ttf"), Path(r"C:\Windows\Fonts\arialbd.ttf"),
             [(Path(r"C:\Windows\Fonts\ARIALUNI.ttf"), None)]),
        ]
        for regular, bold, fallbacks in candidates:
            if not regular.exists():
                continue
            try:
                self.add_font("Main", "", str(regular))
                self.add_font("Main", "B", str(bold if bold and bold.exists() else regular))
                names = []
                for i, (fb_reg, fb_bold) in enumerate(fallbacks):
                    if fb_reg.exists():
                        name = f"Fallback{i}"
                        self.add_font(name, "", str(fb_reg))
                        self.add_font(name, "B", str(fb_bold if fb_bold and fb_bold.exists() else fb_reg))
                        names.append(name)
                if names:
                    self.set_fallback_fonts(names, exact_match=False)
                self.family, self.unicode = "Main", True
                try:
                    self.set_text_shaping(True)
                except Exception as exc:
                    log.warning("Text shaping unavailable (%s).", exc)
                return
            except Exception as exc:
                log.warning("Failed to load font %s: %s", regular, exc)
        log.warning("No Unicode font found; using Helvetica.")

    def t(self, text: Any) -> str:
        text = str(text or "").replace("\r\n", "\n").replace("\t", "    ")
        if self.unicode:
            return text
        return text.translate(_LATIN1_MAP).encode("latin-1", "replace").decode("latin-1")

    def font(self, style: str = "", size: float = 10.5) -> None:
        style_norm = (style or "").upper().strip()
        # Fall back to regular if italic is not registered for the font family
        font_key = f"{self.family.lower()}{style_norm.lower()}"
        if font_key not in self.fonts:
            if "B" in style_norm and f"{self.family.lower()}b" in self.fonts:
                style_norm = "B"
            else:
                style_norm = ""
        self.set_font(self.family, style_norm, size)

    def footer(self) -> None:
        self.set_draw_color(*LINE)
        self.line(20, self.h - 16, self.w - 20, self.h - 16)
        self.set_y(-13)
        self.font("", 8)
        self.set_text_color(*MUTED)
        self.cell(0, 6, self.t("Employee Happiness Awards  |  Confidential"), align="L")
        self.set_x(20)
        self.cell(0, 6, self.t(f"Page {self.page_no()} of {{nb}}"), align="R")


def _resolve_logo(logo_path: Path | None = None) -> Path | None:
    """Logo resolution: passed path -> config -> static/eha_logo.png -> logo.png."""
    if logo_path and Path(logo_path).is_file():
        return Path(logo_path)
    for candidate in [
        config.EHA_LOGO_PATH,
        config.STATIC_DIR / "eha_logo.png",
        config.BASE_DIR / "EHA - Logo 2026 W.png",
        config.BASE_DIR / "EHA - Logo 2026 B.png",
        config.STATIC_DIR / "logo.png",
        config.BASE_DIR / "logo.png",
        config.STATIC_DIR / "customer_logo.png",
    ]:
        if candidate.is_file():
            return candidate
    return None


def _title_block(pdf: ReportPDF, company: str, logo_path: Path | None = None) -> None:
    pdf.set_fill_color(*CHARCOAL)
    pdf.rect(0, 0, pdf.w, 46, style="F")
    pdf.set_fill_color(*EHA_YELLOW)
    pdf.rect(0, 46, pdf.w, 1.6, style="F")

    logo = _resolve_logo(logo_path)
    has_logo = False
    logo_h = 34
    logo_w = 45
    if logo:
        try:
            # Official logo is 4:3-ish; fit it by height so it never overflows the header band.
            pdf.image(str(logo), x=pdf.w - 20 - logo_w, y=6, h=logo_h)
            has_logo = True
        except Exception as exc:
            log.warning("Could not render logo %s: %s", logo, exc)

    if not has_logo:
        # Fallback badge if the logo file is missing
        bx = pdf.w - 55
        by = 10
        pdf.set_draw_color(*EHA_YELLOW)
        pdf.set_line_width(0.8)
        pdf.set_fill_color(*CHARCOAL)
        pdf.rect(bx, by, 35, 26, style="DF")
        pdf.set_line_width(0.2)
        pdf.set_xy(bx, by + 4)
        pdf.font("B", 13)
        pdf.set_text_color(*EHA_YELLOW)
        pdf.cell(35, 6, pdf.t("EHA"), align="C")
        pdf.set_xy(bx, by + 12)
        pdf.font("", 6.5)
        pdf.set_text_color(*OFFWHITE)
        pdf.cell(35, 4, pdf.t("AWARDS 2026"), align="C")

    # Header category & company title
    pdf.set_xy(20, 11)
    pdf.font("B", 8.5)
    pdf.set_text_color(*EHA_YELLOW)
    pdf.cell(0, 5, pdf.t("EHA | Insights & Analysis Report"), new_x="LMARGIN", new_y="NEXT")

    pdf.set_x(20)
    pdf.set_text_color(*OFFWHITE)
    title_w = pdf.w - 20 - logo_w - 20 - 6
    pdf.font("B", 20 if len(company) <= 24 else 15)
    pdf.multi_cell(title_w, 8.5, pdf.t(company), align="L", new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(54)


def _details_block(pdf: ReportPDF, details: list[tuple[str, str]]) -> None:
    """Render the (unnumbered) Company Information block with clean wrapping."""
    w = pdf.w - 40
    col_w = w / 2
    top = pdf.get_y()
    line_h = 4.6

    # Group into 2-column rows; an odd trailing item (e.g. Presenter) spans full width.
    rows: list[list[tuple[str, str, float, float]]] = []
    for i in range(0, len(details), 2):
        if i + 1 < len(details):
            l_lbl, l_val = details[i]
            r_lbl, r_val = details[i + 1]
            rows.append([
                (l_lbl, l_val, 24, col_w - 8),
                (r_lbl, r_val, 24 + col_w, col_w - 8),
            ])
        else:
            lbl, val = details[i]
            rows.append([(lbl, val, 24, w - 8)])

    # Pre-measure row heights so the card background wraps all text cleanly.
    row_heights: list[float] = []
    pdf.font("B", 9.5)
    for row in rows:
        max_lines = 1
        for _, val, _, cell_w in row:
            lines = pdf.multi_cell(cell_w, line_h, pdf.t(val), dry_run=True, output="LINES")
            max_lines = max(max_lines, len(lines) or 1)
        row_heights.append(max(13.5, 4.4 + max_lines * line_h + 3.4))

    total_h = sum(row_heights) + 4
    pdf.set_fill_color(*OFFWHITE)
    pdf.set_draw_color(*LINE)
    pdf.rect(20, top, w, total_h, style="DF")
    pdf.set_fill_color(*EHA_YELLOW)
    pdf.rect(20, top, 1.4, total_h, style="F")

    y = top + 3
    for row, rh in zip(rows, row_heights):
        for label, value, x, cell_w in row:
            pdf.set_xy(x, y)
            pdf.font("", 7.5)
            pdf.set_text_color(*MUTED)
            pdf.cell(cell_w, 4, pdf.t(label.upper()))

            pdf.set_xy(x, y + 4.2)
            pdf.font("B", 9.5)
            pdf.set_text_color(*CHARCOAL)
            pdf.multi_cell(cell_w, line_h, pdf.t(value), align="L")
        y += rh

    pdf.set_y(top + total_h + 8)


def _section_heading(pdf: ReportPDF, number: str, title: str, min_space: float = 55) -> None:
    if pdf.get_y() > pdf.h - min_space:
        pdf.add_page()
    pdf.font("B", 12.5)
    pdf.set_text_color(*CHARCOAL)
    pdf.cell(0, 7, pdf.t(f"{number}. {title}"), new_x="LMARGIN", new_y="NEXT")
    y = pdf.get_y() + 0.5
    pdf.set_fill_color(*EHA_YELLOW)
    pdf.rect(20, y, 16, 1.2, style="F")
    pdf.set_y(y + 5)


def _subheading(pdf: ReportPDF, text: str, min_space: float = 35) -> None:
    """Charcoal sub-heading with a small yellow marker (readable on white)."""
    if pdf.get_y() > pdf.h - min_space:
        pdf.add_page()
    y = pdf.get_y()
    pdf.set_fill_color(*EHA_YELLOW)
    pdf.rect(20, y + 1.2, 2.4, 3.6, style="F")
    pdf.set_x(25)
    pdf.font("B", 9.8)
    pdf.set_text_color(*CHARCOAL)
    pdf.cell(0, 6, pdf.t(text), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)


def _bullet_list(pdf: ReportPDF, items: list[str], numbered: bool = False) -> None:
    w = pdf.w - 40
    for i, item in enumerate(items, 1):
        if pdf.get_y() > pdf.h - 30:
            pdf.add_page()
        y = pdf.get_y()
        pdf.font("", 9.5)
        pdf.set_text_color(*CHARCOAL)
        if numbered:
            pdf.set_xy(20, y)
            pdf.cell(6, 5.4, pdf.t(f"{i}."))
        else:
            pdf.set_fill_color(*EHA_YELLOW)
            pdf.rect(21, y + 2, 1.8, 1.8, style="F")
        pdf.set_xy(26, y)
        pdf.multi_cell(w - 6, 5.4, pdf.t(item), align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1.5)
    pdf.ln(2)


def _render_executive_overview(pdf: ReportPDF, overview: str) -> None:
    if not overview:
        return
    _section_heading(pdf, "1", "Executive Overview", min_space=55)
    w = pdf.w - 40
    pdf.font("", 10)
    pdf.set_text_color(*CHARCOAL)
    paragraphs = [p.strip() for p in overview.split("\n\n") if p.strip()]
    if not paragraphs:
        paragraphs = [overview.strip()]
    for p in paragraphs:
        pdf.multi_cell(w, 5.8, pdf.t(p), align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)
    pdf.ln(4)


def _render_pillars(pdf: ReportPDF, pillars: list[dict], category: str | None = None) -> None:
    if not pillars:
        return
    _section_heading(pdf, "2", "Employee Initiatives & Practices", min_space=105)
    w = pdf.w - 40

    pdf.font("", 9)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(
        w, 4.8,
        pdf.t("Initiatives and practices shared in the presentation, grouped by the relevant employee lifecycle pillars."),
        align="L", new_x="LMARGIN", new_y="NEXT",
    )
    pdf.ln(4)

    for item in pillars:
        if pdf.get_y() > pdf.h - 55:
            pdf.add_page()

        pillar_name = item.get("pillar_name") or "Employee Lifecycle Pillar"
        practices = item.get("initiatives_and_practices") or ""

        # Pillar badge: light yellow tint, yellow accent bar, charcoal text
        y = pdf.get_y()
        pdf.set_fill_color(*EHA_YELLOW_BG)
        pdf.rect(20, y, w, 7.5, style="F")
        pdf.set_fill_color(*EHA_YELLOW)
        pdf.rect(20, y, 1.6, 7.5, style="F")
        pdf.set_xy(24, y)
        pdf.font("B", 10)
        pdf.set_text_color(*CHARCOAL)
        pdf.cell(w - 6, 7.5, pdf.t(pillar_name), align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2.5)

        pdf.font("", 9.5)
        pdf.set_text_color(*CHARCOAL)
        pdf.multi_cell(w, 5.4, pdf.t(practices), align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(5)


def _render_key_findings_and_impact(pdf: ReportPDF, impact: dict) -> None:
    if not impact:
        return
    outcomes = impact.get("measurable_outcomes") or []
    _section_heading(pdf, "3", "Key Findings & Impact", min_space=90 if outcomes else 60)
    w = pdf.w - 40

    pdf.font("", 8.8)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(
        w, 4.6,
        pdf.t("All figures and outcomes below are as reported by the organisation during the presentation and Q&A."),
        align="L", new_x="LMARGIN", new_y="NEXT",
    )
    pdf.ln(3.5)

    if outcomes:
        _subheading(pdf, "Reported Outcomes & Comparative Figures", min_space=50)

        # Set every style explicitly. fpdf2 tables inherit the *current* fill/text/draw
        # colours, which previously leaked the orange heading bar into the table body.
        pdf.set_fill_color(255, 255, 255)
        pdf.set_text_color(*CHARCOAL)
        pdf.set_draw_color(*LINE)
        pdf.font("", 9)
        try:
            head_style = FontFace(color=CHARCOAL, fill_color=SLATE_HEADER, emphasis="B")
            with pdf.table(
                col_widths=(42, 32, 32, 64),
                headings_style=head_style,
                text_align=("LEFT", "LEFT", "LEFT", "LEFT"),
                line_height=5.4,
                borders_layout="HORIZONTAL_LINES",
                cell_fill_color=ROW_ALT,
                cell_fill_mode="ROWS",
            ) as table:
                header = table.row()
                header.cell(pdf.t("Metric"))
                header.cell(pdf.t("Baseline / Comparison"))
                header.cell(pdf.t("Reported Result"))
                header.cell(pdf.t("Context"))

                for row_data in outcomes:
                    row = table.row()
                    row.cell(pdf.t(row_data.get("metric_name") or ""))
                    row.cell(pdf.t(row_data.get("baseline_or_previous") or "Not stated"))
                    row.cell(pdf.t(row_data.get("achieved_result") or ""))
                    row.cell(pdf.t(row_data.get("context_and_significance") or ""))
            pdf.ln(5)
        except Exception as exc:
            log.warning("Table layout fallback triggered: %s", exc)
            pdf.set_text_color(*CHARCOAL)
            for row_data in outcomes:
                pdf.font("B", 9)
                pdf.cell(w, 5, pdf.t(f"• {row_data.get('metric_name')}: {row_data.get('achieved_result')} (Baseline: {row_data.get('baseline_or_previous')})"), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(3)

    survey = impact.get("survey_and_qualitative_feedback")
    if survey:
        _subheading(pdf, "Employee Survey Results & Feedback", min_space=45)
        pdf.font("", 9.5)
        pdf.set_text_color(*CHARCOAL)
        pdf.multi_cell(w, 5.4, pdf.t(survey), align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(4)

    progress = impact.get("progress_against_objectives")
    if progress:
        _subheading(pdf, "Progress Against Stated Objectives", min_space=45)
        pdf.font("", 9.5)
        pdf.set_text_color(*CHARCOAL)
        pdf.multi_cell(w, 5.4, pdf.t(progress), align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(5)


def _render_feedback_and_next_steps(pdf: ReportPDF, fb: dict) -> None:
    if not fb:
        return
    observations = fb.get("key_observations") or []
    opportunities = fb.get("areas_of_opportunity") or []
    next_steps = fb.get("suggested_next_steps") or []
    if not (observations or opportunities or next_steps):
        return

    _section_heading(pdf, "4", "Feedback & Next Steps", min_space=65)

    if observations:
        _subheading(pdf, "Key Observations")
        _bullet_list(pdf, observations)
    if opportunities:
        _subheading(pdf, "Areas of Opportunity")
        _bullet_list(pdf, opportunities)
    if next_steps:
        _subheading(pdf, "Suggested Next Steps")
        _bullet_list(pdf, next_steps, numbered=True)


def _render_conclusion(pdf: ReportPDF, conclusion: str) -> None:
    if not conclusion:
        return
    _section_heading(pdf, "5", "Conclusion", min_space=55)
    w = pdf.w - 40

    pdf.font("", 9.8)
    pdf.set_text_color(*CHARCOAL)
    y0 = pdf.get_y()
    pdf.set_x(25)
    pdf.multi_cell(w - 5, 5.6, pdf.t(conclusion), align="L", new_x="LMARGIN", new_y="NEXT")
    y1 = pdf.get_y()
    if y1 > y0:  # accent bar beside the paragraph
        pdf.set_fill_color(*EHA_YELLOW)
        pdf.rect(20, y0, 1.6, y1 - y0, style="F")
    pdf.ln(6)


def build_pdf(analysis: dict, source_name: str, report_id: str, generated_at: datetime,
              out_dir: Path | None = None) -> Path:
    """Render the official EHA report to temp/<report_id>.pdf and return the path."""
    out_dir = out_dir or config.TEMP_DIR
    out_dir.mkdir(exist_ok=True)

    comp_info = analysis.get("company_info") or {}
    company = clean_company(comp_info.get("company_name") or analysis.get("company_name", ""))
    category = comp_info.get("award_category") or analysis.get("company_category", "Not mentioned")
    edition = comp_info.get("awards_edition") or config.DEFAULT_AWARDS_EDITION
    industry = comp_info.get("industry") or "Not specified"
    headcount = comp_info.get("employee_headcount") or "Not specified"
    established = comp_info.get("year_of_establishment") or "Not specified"
    presenter = comp_info.get("presenter_name_and_designation") or "Not specified"

    pdf = ReportPDF()
    pdf.add_page()

    # Title block
    _title_block(pdf, company)

    # Company Information (introductory block, not numbered; omit unavailable details)
    raw_company = comp_info.get("company_name") or analysis.get("company_name", "")
    details: list[tuple[str, str]] = []
    if is_available_detail(raw_company):
        details.append(("Company Name", company))
    if is_available_detail(category):
        details.append(("Award Category", category))
    if is_available_detail(edition):
        details.append(("Awards Edition", edition))
    if is_available_detail(industry):
        details.append(("Industry", industry))
    if is_available_detail(headcount):
        details.append(("Employee Headcount", headcount))
    if is_available_detail(established):
        details.append(("Year of Establishment", established))
    if is_available_detail(presenter):
        details.append(("Presenter Name & Designation", presenter))
    if details:
        _details_block(pdf, details)

    # 1. Executive Overview
    overview = analysis.get("executive_overview") or analysis.get("summary") or ""
    _render_executive_overview(pdf, overview)

    # 2. Employee Initiatives & Practices (Pillars)
    pillars = analysis.get("pillars_analysis") or []
    _render_pillars(pdf, pillars, category)

    # 3. Key Findings & Impact
    impact = analysis.get("key_findings_and_impact") or {}
    _render_key_findings_and_impact(pdf, impact)

    # 4. Feedback & Next Steps
    feedback = analysis.get("feedback_and_next_steps") or {}
    _render_feedback_and_next_steps(pdf, feedback)

    # 5. Conclusion
    conclusion = analysis.get("conclusion") or ""
    _render_conclusion(pdf, conclusion)

    out_path = out_dir / f"{report_id}.pdf"
    pdf.output(str(out_path))
    log.info("EHA Report PDF written to %s", out_path)
    return out_path
