"""Ranking report as a PDF (A4 landscape) or a CSV, built from the result of Ranker.rank()."""
from __future__ import annotations

import csv
import io
from xml.sax.saxutils import escape

UI = {
    "fr": {"title": "Rapport de classement", "job": "Poste", "criteria": "Critères", "must": "Obligatoires",
           "nice": "Souhaitées", "years": "Expérience minimale", "languages": "Langues", "degree": "Études minimales",
           "none": "-", "rank": "#", "candidate": "Candidat", "contact": "Coordonnées", "score": "Compat.",
           "level": "Niveau", "met": "Critères", "missing": "Manque / à vérifier", "details": "Détail par candidat",
           "unscored": "Candidatures non évaluées", "counts": "Répartition", "verify": "À vérifier",
           "corrected": "Corrigé par le recruteur", "unit_years": "an(s)", "page": "Page"},
    "en": {"title": "Ranking report", "job": "Job", "criteria": "Criteria", "must": "Must-have",
           "nice": "Nice-to-have", "years": "Minimum experience", "languages": "Languages", "degree": "Minimum education",
           "none": "-", "rank": "#", "candidate": "Candidate", "contact": "Contact", "score": "Match",
           "level": "Level", "met": "Criteria", "missing": "Missing / to verify", "details": "Details per candidate",
           "unscored": "Applications not scored", "counts": "Breakdown", "verify": "To verify",
           "corrected": "Corrected by the recruiter", "unit_years": "year(s)", "page": "Page"},
}
TIER_COLOURS = {"strong": "#1b7f3b", "medium": "#b7791f", "weak": "#c05621", "filtered": "#9b2c2c"}


def _safe(text):
    """Text the built-in PDF fonts can draw (Latin-1): other symbols become '?'."""
    return str(text).encode("cp1252", "replace").decode("cp1252")


def _who(r):
    c = r.get("contact") or {}
    return c.get("name") or r.get("filename") or r.get("id")


def _contact(r):
    c = r.get("contact") or {}
    return " / ".join(x for x in (c.get("email"), c.get("phone")) if x) or "-"


def _criteria_lines(job, t):
    degree = job.get("min_degree_label") or t["none"]
    return [(t["must"], ", ".join(job.get("must") or []) or t["none"]),
            (t["nice"], ", ".join(job.get("nice") or []) or t["none"]),
            (t["years"], ("%g %s" % (job["min_years"], t["unit_years"])) if job.get("min_years") else t["none"]),
            (t["languages"], ", ".join(job.get("languages") or []) or t["none"]),
            (t["degree"], degree)]


def csv_report(result):
    lang = result.get("lang", "fr")
    t = UI.get(lang, UI["fr"])
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["rank", "id", "name", "email", "phone", "score", "level", "criteria_met", "criteria_total",
                "missing", "to_verify", "skills", "years", "education", "languages", "corrected", "validated"])
    for r in result["ranking"]:
        c, rd = r.get("contact") or {}, r["read"]
        w.writerow([r["rank"], r["id"], c.get("name", ""), c.get("email", ""), c.get("phone", ""), r["score"], r["level"],
                    r["criteria_met"], r["criteria_total"], "; ".join(r["missing"]), "; ".join(r["to_verify"]),
                    "; ".join(s["name"] for s in rd["skills"] if not s["implied"]),
                    "" if rd["years"] is None else rd["years"], rd["degree_label"], "; ".join(rd["languages"]),
                    "yes" if r["corrected"] else "", "yes" if r["validated"] else ""])
    for u in result.get("unscored", []):
        w.writerow(["", u["id"], "", "", "", "", t["unscored"], "", "", u["reason"]])
    return out.getvalue()


def pdf_report(result):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    lang = result.get("lang", "fr")
    t = UI.get(lang, UI["fr"])
    styles = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=8.5, leading=10.5)
    small = ParagraphStyle("small", parent=body, fontSize=7.5, leading=9, textColor=colors.HexColor("#444444"))
    p = lambda text, style=body: Paragraph(escape(_safe(text)), style)

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.drawString(12 * mm, 8 * mm, _safe(result.get("notice", ""))[:210])
        canvas.drawRightString(landscape(A4)[0] - 12 * mm, 8 * mm, "%s %d" % (t["page"], doc.page))
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=14 * mm, title=_safe(t["title"]))
    job = result["job"]
    story = [Paragraph(escape(_safe("%s - %s" % (t["title"], job.get("title") or t["job"]))), styles["Title"])]
    crit = Table([[p(k), p(v)] for k, v in _criteria_lines(job, t)], colWidths=[40 * mm, 220 * mm])
    crit.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 8), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                              ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.lightgrey)]))
    counts = ", ".join("%s: %d" % (_safe_label(lang, k), n) for k, n in result["counts"].items())
    story += [p(t["criteria"], styles["Heading3"]), crit, Spacer(1, 3 * mm),
              p("%s - %s" % (t["counts"], counts)), Spacer(1, 4 * mm)]

    head = [t["rank"], t["candidate"], t["contact"], t["score"], t["level"], t["met"], t["missing"]]
    rows = [[p(h, small) for h in head]]
    style = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef5")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("GRID", (0, 0), (-1, -1), 0.25, colors.lightgrey)]
    for i, r in enumerate(result["ranking"], 1):
        extra = list(r["missing"]) + ["%s: %s" % (t["verify"], f) for f in r["to_verify"]]
        rows.append([p(r["rank"]), p(_who(r)), p(_contact(r), small), p("%d %%" % round(r["score"])), p(r["level"]),
                     p("%d/%d" % (r["criteria_met"], r["criteria_total"])), p("; ".join(extra) or "-", small)])
        style.append(("TEXTCOLOR", (4, i), (4, i), colors.HexColor(TIER_COLOURS.get(r["tier"], "#000000"))))
    table = Table(rows, colWidths=[9 * mm, 48 * mm, 62 * mm, 18 * mm, 24 * mm, 20 * mm, 79 * mm], repeatRows=1)
    table.setStyle(TableStyle(style))
    story += [table, Spacer(1, 6 * mm), p(t["details"], styles["Heading3"])]
    for r in result["ranking"]:
        story.append(p("%d. %s - %d %% (%s)%s" % (r["rank"], _who(r), round(r["score"]), r["level"],
                                                  " - " + t["corrected"] if r["corrected"] else ""),
                       ParagraphStyle("h", parent=body, fontName="Helvetica-Bold", spaceBefore=4)))
        story.append(p(" | ".join(r["reasons"]), small))
    if result.get("unscored"):
        story += [Spacer(1, 4 * mm), p(t["unscored"], styles["Heading3"])]
        story += [p("%s - %s" % (u["id"], u["reason"]), small) for u in result["unscored"]]
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def _safe_label(lang, tier):
    from .ranking import TIER_LABELS
    return TIER_LABELS[lang][tier]
