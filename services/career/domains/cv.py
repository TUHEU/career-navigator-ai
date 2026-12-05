"""CV analysis: pull skills, experience, languages and education out of CV text, then rank jobs.

Transparent rules, no black box: skills are found by matching the taxonomy's names/aliases as whole
words (accents and case ignored, the longest alias wins); years come from the date ranges of the
experience section, or from phrases like "3 years of experience" / "5 ans d'experience"; education
and languages from degree and language words. Every field comes with a confidence, and everything that
was *assumed* is reported back so the person can correct it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from core.text import normalize

from .cvfile import extract_text
from .cvparse import DEGREE_LABELS, ParsedCV, parse_cv

MAX_CHARS = 60_000
_YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:years?|yrs?|ans?)\b")
LOW_CONFIDENCE = 0.7
FIELD_NAMES = {"skills": "skills", "years": "years", "degree": "education", "languages": "languages",
               "titles": "jobs"}


def education_of(degree):
    """Level used by the job-match network: bachelor-level diplomas (BTS, HND...) count as bachelor."""
    return "master" if degree >= 4 else "bachelor" if degree >= 2 else "secondary" if degree == 1 else None


def degree_of(education):
    """Inverse of :func:`education_of` for a value typed by a person."""
    return {"secondary": 1, "bachelor": 3, "master": 4}.get(education, 0)


def degree_label(level):
    return DEGREE_LABELS.get(level, "")


@dataclass
class Reading:
    """What was read in a CV text (before any assumption is made)."""
    skills: dict = field(default_factory=dict)         # skill id -> mentions
    parsed: ParsedCV = field(default_factory=ParsedCV)
    years: float | None = None
    years_source: str = ""
    degree: int = 0
    confidence: dict = field(default_factory=dict)

    @property
    def to_verify(self):
        """Fields that feed the score and were read with low confidence (the jobs held are informational only)."""
        return sorted(FIELD_NAMES.get(k, k) for k, v in self.confidence.items() if v < LOW_CONFIDENCE and k != "titles")


class CvAnalyzer:
    def __init__(self, advisor):
        self.advisor = advisor
        entries = {}
        for sid, s in advisor.skills.items():
            for a in [s["name"], *s["aliases"]]:
                n = normalize(a)
                if n and n not in entries:
                    entries[n] = sid
        self.alias_to_skill = entries
        ordered = sorted(entries.items(), key=lambda kv: -len(kv[0]))
        self.patterns = [(re.compile(r"(?<![a-z0-9])" + re.escape(a) + r"(?![a-z0-9])"), sid) for a, sid in ordered]

    # ------------------------------------------------------------------ reading
    def find_skills(self, text):
        """{skill id: mentions}. Longest aliases claim their characters first, so "next js" is not also "js"."""
        norm = normalize(text[:MAX_CHARS])
        taken = bytearray(len(norm))
        found = {}
        for pat, sid in self.patterns:
            for m in pat.finditer(norm):
                s, e = m.span()
                if any(taken[s:e]):
                    continue
                taken[s:e] = b"\x01" * (e - s)
                found[sid] = found.get(sid, 0) + 1
        return found

    def read(self, text, ocr_confidence=None, today=None, lenient=True):
        """``lenient`` also accepts a bare "3 ans" as experience (fine for a person analysing their own CV; the
        recruiter ranking switches it off because that wording can also be an age)."""
        text = str(text or "")[:MAX_CHARS]
        found = self.find_skills(text)
        parsed = parse_cv(text, lambda t: list(self.find_skills(t)), today=today, ocr_confidence=ocr_confidence)
        confidence = dict(parsed.confidence)
        years, source = parsed.years, parsed.years_source
        if years is None and lenient:                        # "3 ans" without the word "experience"
            claims = [int(y) for y in _YEARS.findall(text.lower().replace(",", " ")) if int(y) <= 40]
            if claims:
                years, source = float(max(claims)), "mentioned"
                confidence["years"] = 0.4
        return Reading(found, parsed, years, source, parsed.degree, confidence)

    def extract(self, text):
        """(skills {id: mentions}, years or None, education or None), the shape the dataset import scripts use."""
        rd = self.read(text)
        return rd.skills, rd.years, education_of(rd.degree)

    def read_file(self, data, use_ocr=True, lenient=True):
        """(text, Reading, file info) of a PDF, Word, ODT, HTML, text or image file."""
        res = extract_text(data, use_ocr=use_ocr)
        info = {"method": res.method, "kind": res.kind, "pages": res.pages,
                "ocr_confidence": None if res.ocr_confidence is None else round(res.ocr_confidence),
                "warnings": res.warnings}
        return res.text, self.read(res.text, res.ocr_confidence, lenient=lenient), info

    # --------------------------------------------------------------- the report
    def analyze(self, text, years=None, education=None, top=8, reading=None, info=None):
        text = str(text or "").strip()
        if len(text) < 20:
            raise ValueError("The CV text is too short to analyse.")
        rd = reading or self.read(text)
        found = rd.skills
        if not found:
            raise ValueError("No known skills found in this CV. Check the text or extend the skill list.")
        edu_d = education_of(rd.degree)
        use_years = float(years) if years is not None else (rd.years if rd.years is not None else 0)
        use_edu = education or edu_d or "secondary"
        # prerequisites of a skill you list are assumed known (React implies JavaScript); shown separately
        implied = sorted(self.advisor.closure(found) - set(found))
        have = sorted(set(found) | set(implied))
        res = self.advisor.match(have, use_years, use_edu)
        assumptions = []
        if years is None and rd.years is None:
            assumptions.append("No 'N years' phrase or dated job found: experience assumed 0.")
        if education is None and edu_d is None:
            assumptions.append("No degree keyword found: education assumed 'secondary' (conservative).")
        # the most valuable skill to add: appears most often as the single missing requirement of strong near-misses
        gap = {}
        for m in res["matches"][:12]:
            if len(m["missing_required"]) <= 2:
                for s in m["missing_required"]:
                    gap[s] = gap.get(s, 0) + m["probability"] + 0.1
        gaps = sorted(gap, key=lambda s: -gap[s])[:5]
        out = {
            "skills": [{"id": s, "name": self.advisor.skills[s]["name"], "mentions": found.get(s, 0),
                        "implied": s not in found} for s in have],
            "years": use_years, "years_detected": rd.years, "years_source": rd.years_source,
            "education": use_edu, "education_detected": edu_d,
            "languages": rd.parsed.languages,
            "experiences": rd.parsed.experiences,
            "confidence": rd.confidence, "to_verify": rd.to_verify,
            "assumptions": assumptions,
            "top_matches": res["matches"][:top],
            "skills_to_add_next": [{"id": s, "name": self.advisor.skills[s]["name"],
                                    "weeks": self.advisor.skills[s]["weeks"]} for s in gaps],
        }
        if info is not None:
            out["reading"] = info
        return out

    def analyze_file(self, data, years=None, education=None, top=8, use_ocr=True):
        text, rd, info = self.read_file(data, use_ocr)
        if not text.strip():
            why = "; ".join(info["warnings"]) or "no text found in the file"
            raise ValueError("Could not read this file: " + why)
        return self.analyze(text, years, education, top, reading=rd, info=info)
