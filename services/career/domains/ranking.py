"""Recruiter side: rank many CVs against one job, with an explained score and a level.

Principles (the recruiter always decides, nothing is rejected automatically)
* Must-have criteria FILTER: a CV that fails one is levelled "filtered out" but stays in the list, with the reasons.
* Nice-to-have criteria and the closeness to the job description raise the score.
* A value that could not be read is "to verify", never counted as a failure.
* Only job-related facts reach the score (skills, years, languages, degree and the words that also appear in the
  job description). Name, e-mail, phone, address, photo, age and sex never do: the name, e-mail and phone are read only
  to be displayed, and are removed from the text before the closeness to the job description is computed.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

from core.text import normalize as plain_normalize

from .contact import extract_contact
from .cv import degree_label, education_of
from .cvparse import DEGREE_LABELS, normalize
from .ranker_model import FEATURES, TrainedModel

TIER_STRONG, TIER_MEDIUM, TIER_WEAK = "strong", "medium", "weak"
TIER_FILTERED, TIER_UNSCORED = "filtered", "unscored"
TIER_ORDER = {TIER_STRONG: 0, TIER_MEDIUM: 1, TIER_WEAK: 2, TIER_FILTERED: 3}
WEIGHTS = {"must": 40.0, "nice": 20.0, "years": 15.0, "languages": 10.0, "degree": 5.0, "similarity": 10.0}
STRONG_AT, MEDIUM_AT = 75.0, 50.0
MAX_CANDIDATES = 50
LANGUAGES = {"fr": ("fr", "french", "francais"), "en": ("en", "english", "anglais")}

TIER_LABELS = {"fr": {"strong": "Fort", "medium": "Moyen", "weak": "Faible", "filtered": "Écarté", "unscored": "Non évalué"},
               "en": {"strong": "Strong", "medium": "Medium", "weak": "Weak", "filtered": "Filtered out",
                      "unscored": "Not scored"}}
_STOP = set("le la les de des du un une et en au aux pour par sur dans avec sans est sont nous vous ils elle "
            "ce cette ces qui que dont ou ainsi chez entre vers sous plus tres the and for with from that "
            "this are was were have has been your you our their his her its into over under about between "
            "through during while where which who will not can poste candidat entreprise company job".split())

_TEXT = {
    "fr": {
        "must": "Compétences obligatoires : %d/%d", "nice": "Compétences souhaitées : %d/%d",
        "missing": "Manque : %s", "years": "Expérience : %s an(s) (minimum %s)",
        "years_unknown": "Expérience non détectée : à vérifier", "need_years": "Expérience >= %s an(s)",
        "languages": "Langues requises : %s", "languages_missing": "Langue manquante : %s",
        "languages_unknown": "Langues non détectées : à vérifier",
        "degree": "Niveau d'études : %s (minimum %s)", "degree_unknown": "Niveau d'études non détecté : à vérifier",
        "model": "Modèle entraîné : %d %% de chances que le recruteur retienne ce CV",
        "similarity": "Proximité avec la description du poste : %d %%",
        "filtered": "Écarté par un critère obligatoire (le CV reste consultable)",
        "unscored": "Aucun critère défini pour ce poste", "lang_names": {"fr": "français", "en": "anglais"},
    },
    "en": {
        "must": "Must-have skills: %d/%d", "nice": "Nice-to-have skills: %d/%d",
        "missing": "Missing: %s", "years": "Experience: %s year(s) (minimum %s)",
        "years_unknown": "Experience not detected: to verify", "need_years": "Experience >= %s year(s)",
        "languages": "Required languages: %s", "languages_missing": "Missing language: %s",
        "languages_unknown": "Languages not detected: to verify",
        "degree": "Education level: %s (minimum %s)", "degree_unknown": "Education level not detected: to verify",
        "model": "Trained model: %d %% chance that the recruiter shortlists this CV",
        "similarity": "Closeness to the job description: %d %%",
        "filtered": "Filtered out by a must-have criterion (the CV stays viewable)",
        "unscored": "No criteria defined for this job", "lang_names": {"fr": "French", "en": "English"},
    },
}


@dataclass
class Criteria:
    must_skills: tuple = ()
    nice_skills: tuple = ()
    min_years: float = 0.0
    languages: tuple = ()           # codes: 'fr', 'en'
    min_degree: int = 0             # 0-5, see cvparse.DEGREE_LABELS
    job_text: str = ""
    strong_at: float = STRONG_AT
    medium_at: float = MEDIUM_AT


@dataclass
class ScoreResult:
    score: float = 0.0
    tier: str = TIER_UNSCORED
    passed_must: bool = True
    matched_must: list = field(default_factory=list)
    missing_must: list = field(default_factory=list)
    matched_nice: list = field(default_factory=list)
    missing_nice: list = field(default_factory=list)
    similarity: float = 0.0
    components: dict = field(default_factory=dict)
    reasons: list = field(default_factory=list)
    to_verify: list = field(default_factory=list)


# ---------------------------------------------------------------- similarity
def _tokens(text):
    return [t for t in re.findall(r"[a-z][a-z0-9+#.]{2,}", normalize(text)) if t.strip(".") and t not in _STOP]


def similarity(job_text, cv_text, corpus=()):
    """Cosine similarity (0-1) restricted to the words of the job description.

    ``corpus`` (the other CVs of the same job) gives a better idf: a word every candidate has says little."""
    vocab = set(_tokens(job_text))
    if len(vocab) < 5:
        return None
    docs = [set(_tokens(c)) & vocab for c in corpus] + [set(_tokens(cv_text)) & vocab]
    n = len(docs)

    def idf(word):
        df = sum(1 for d in docs if word in d)
        return math.log((n + 1.0) / (df + 1.0)) + 1.0

    def vector(tokens):
        counts = {}
        for t in tokens:
            if t in vocab:
                counts[t] = counts.get(t, 0) + 1
        return {w: (1 + math.log(c)) * idf(w) for w, c in counts.items()}

    a, b = vector(_tokens(job_text)), vector(_tokens(cv_text))
    dot = sum(a[w] * b[w] for w in a if w in b)
    na, nb = math.sqrt(sum(v * v for v in a.values())), math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def blind_text(text, contact):
    """The CV text without the candidate's name, e-mail and phone (they must not influence the score)."""
    for value in (contact.get("name"), contact.get("email"), contact.get("phone")):
        if value:
            text = re.sub(re.escape(value), " ", text, flags=re.I)
    return text


# ------------------------------------------------------------------ scoring
def _num(value):
    return ("%g" % value).replace(".", ",")


def _score_skills(res, parts, t, have, criteria, label):
    must, nice = list(dict.fromkeys(criteria.must_skills)), list(dict.fromkeys(criteria.nice_skills))
    if must:
        res.matched_must = [s for s in must if s in have]
        res.missing_must = [s for s in must if s not in have]
        parts["must"] = len(res.matched_must) / float(len(must))
        res.reasons.append(t["must"] % (len(res.matched_must), len(must)))
        if res.missing_must:
            res.reasons.append(t["missing"] % ", ".join(label(s) for s in res.missing_must))
            res.passed_must = False
    if nice:
        res.matched_nice = [s for s in nice if s in have]
        res.missing_nice = [s for s in nice if s not in have]
        parts["nice"] = len(res.matched_nice) / float(len(nice))
        res.reasons.append(t["nice"] % (len(res.matched_nice), len(nice)))
        if res.missing_nice:
            res.reasons.append(t["missing"] % ", ".join(label(s) for s in res.missing_nice))


def _score_years(res, parts, t, cv, criteria):
    if not (criteria.min_years and criteria.min_years > 0):
        return
    if cv.years is None:
        parts["years"] = 0.0
        res.reasons.append(t["years_unknown"])
        res.to_verify.append("years")
        return
    parts["years"] = min(cv.years / float(criteria.min_years), 1.0)
    res.reasons.append(t["years"] % (_num(cv.years), _num(criteria.min_years)))
    if cv.years < criteria.min_years:
        res.passed_must = False


def _score_languages(res, parts, t, cv, criteria):
    req = list(dict.fromkeys(criteria.languages))
    if not req:
        return
    names = t["lang_names"]
    if not cv.languages:
        parts["languages"] = 0.0
        res.reasons.append(t["languages_unknown"])
        res.to_verify.append("languages")
        return
    missing = [c for c in req if c not in cv.languages]
    parts["languages"] = (len(req) - len(missing)) / float(len(req))
    if missing:
        res.reasons.append(t["languages_missing"] % ", ".join(names.get(c, c) for c in missing))
        res.passed_must = False
    else:
        res.reasons.append(t["languages"] % ", ".join(names.get(c, c) for c in req))


def _score_degree(res, parts, t, cv, criteria):
    if not (criteria.min_degree and criteria.min_degree > 0):
        return
    if not cv.degree:
        parts["degree"] = 0.0
        res.reasons.append(t["degree_unknown"])
        res.to_verify.append("degree")
        return
    parts["degree"] = min(cv.degree / float(criteria.min_degree), 1.0)
    res.reasons.append(t["degree"] % (DEGREE_LABELS[cv.degree], DEGREE_LABELS.get(criteria.min_degree, "")))
    if cv.degree < criteria.min_degree:
        res.passed_must = False


def _tier_of(res, criteria):
    if not res.passed_must:
        return TIER_FILTERED
    if res.score >= criteria.strong_at:
        return TIER_STRONG
    return TIER_MEDIUM if res.score >= criteria.medium_at else TIER_WEAK


def _finalize(res, parts, t, criteria, model):
    total_weight = sum(WEIGHTS[k] for k in parts)
    for key, ratio in parts.items():
        weight = WEIGHTS[key] * 100.0 / total_weight
        res.components[key] = {"ratio": round(ratio, 3), "weight": round(weight, 1), "points": round(ratio * weight, 1)}
    res.score = round(sum(c["points"] for c in res.components.values()), 1)
    if model is not None:
        res.score = model.score(parts)
        for key, value in model.contributions(parts).items():
            if key in res.components:
                res.components[key].update(weight=round(model.weights[FEATURES.index(key)], 2), points=round(value, 2))
        res.reasons.append(t["model"] % round(res.score))
    res.tier = _tier_of(res, criteria)
    if res.tier == TIER_FILTERED:
        res.reasons.append(t["filtered"])


def score_cv(cv, cv_text, criteria, corpus=(), lang="fr", model=None, names=None):
    """:class:`ScoreResult` for ``cv`` (any object with skills, years, languages, degree)."""
    t = _TEXT.get(lang, _TEXT["fr"])
    names = names or {}
    res, parts = ScoreResult(), {}
    _score_skills(res, parts, t, set(cv.skills), criteria, lambda s: names.get(s, s))
    _score_years(res, parts, t, cv, criteria)
    _score_languages(res, parts, t, cv, criteria)
    _score_degree(res, parts, t, cv, criteria)
    sim = similarity(criteria.job_text, cv_text, corpus) if criteria.job_text else None
    if sim is not None:
        res.similarity, parts["similarity"] = sim, sim
        res.reasons.append(t["similarity"] % round(sim * 100))
    if not parts:
        res.tier, res.reasons = TIER_UNSCORED, [t["unscored"]]
        return res
    _finalize(res, parts, t, criteria, model)
    return res


def criteria_summary(cv, criteria, lang="fr", names=None):
    """(criteria met, criteria defined, what is missing): « 5 criteria out of 6, Docker is missing »."""
    t, names = _TEXT.get(lang, _TEXT["fr"]), names or {}
    skills = list(dict.fromkeys(list(criteria.must_skills) + list(criteria.nice_skills)))
    missing = [names.get(s, s) for s in skills if s not in set(cv.skills)]
    total = len(skills)
    if criteria.min_years and criteria.min_years > 0:
        total += 1
        if cv.years is None or cv.years < criteria.min_years:
            missing.append(t["need_years"] % _num(criteria.min_years))
    languages = list(dict.fromkeys(criteria.languages))
    total += len(languages)
    missing += [t["lang_names"].get(code, code) for code in languages if code not in cv.languages]
    if criteria.min_degree and criteria.min_degree > 0:
        total += 1
        if cv.degree < criteria.min_degree:
            missing.append(DEGREE_LABELS.get(criteria.min_degree, ""))
    return total - len(missing), total, missing


def keyword_baseline(cv_text, criteria, names):
    """The naive reference to beat: share of the criteria skill NAMES found as plain words (0-100)."""
    ids = list(dict.fromkeys(list(criteria.must_skills) + list(criteria.nice_skills)))
    if not ids:
        return 0.0
    norm = plain_normalize(cv_text)
    return round(100.0 * sum(1 for s in ids if plain_normalize(names.get(s, s)) in norm) / len(ids), 1)


def parts_of(result):
    """Criterion ratios of a score result, in the form the model expects."""
    return {name: value["ratio"] for name, value in result.components.items()}


# ------------------------------------------------------------------ the ranker
class Ranker:
    VERSION = "ranker-v1"

    def __init__(self, advisor, analyzer, model, metrics, audit=None):
        self.advisor, self.analyzer = advisor, analyzer
        self.model, self.metrics, self.audit = model, metrics, audit
        self.names = {sid: s["name"] for sid, s in advisor.skills.items()}

    # ----------------------------------------------------------- construction
    @classmethod
    def build(cls, advisor, analyzer, model_dir, retrain=False, weights_path=None, audit=None):
        """Model precedence: a custom weights file (trained on your own hiring decisions), else the cached
        synthetic-data model, else train that one now."""
        if weights_path and Path(weights_path).is_file():
            try:
                model = TrainedModel.load(weights_path)
                return cls(advisor, analyzer, model, {"data": model.meta.get("data", "custom"),
                                                     "source": str(weights_path), **model.meta}, audit)
            except (OSError, ValueError, KeyError, TypeError):
                pass                                   # unreadable custom file: fall back to the default model
        cache = Path(model_dir) / "ranker.json"
        if cache.exists() and not retrain:
            try:
                blob = json.loads(cache.read_text(encoding="utf-8"))
                if blob.get("version") == cls.VERSION:
                    return cls(advisor, analyzer, TrainedModel.from_dict(blob["model"]), blob.get("metrics", {}), audit)
            except (ValueError, KeyError, OSError, TypeError):
                pass
        from .rank_eval import train_synthetic
        model, metrics = train_synthetic(advisor, analyzer)
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps({"version": cls.VERSION, "metrics": metrics, "model": model.to_dict()}),
                             encoding="utf-8")
        except OSError:
            pass
        return cls(advisor, analyzer, model, metrics, audit)

    # ------------------------------------------------------------- the job
    def skill_ids(self, values, what="skill"):
        out, bad = [], []
        for v in values or []:
            key = str(v).strip()
            sid = key if key in self.advisor.skills else self.analyzer.alias_to_skill.get(plain_normalize(key))
            if sid is None:
                bad.append(key)
            elif sid not in out:
                out.append(sid)
        if bad:
            raise ValueError(f"Unknown {what}(s): {', '.join(bad)}")
        return out

    @staticmethod
    def language_codes(values):
        out = []
        for v in values or []:
            key = plain_normalize(str(v))
            code = next((c for c, names in LANGUAGES.items() if key in names), None)
            if code is None:
                raise ValueError(f"Unknown language: {v} (use fr or en)")
            if code not in out:
                out.append(code)
        return out

    @staticmethod
    def degree_level(value):
        if value in (None, "", "any"):
            return 0
        if isinstance(value, str) and not value.strip().isdigit():
            if value not in ("secondary", "bachelor", "master"):
                raise ValueError("min_degree must be 0-5, secondary, bachelor or master")
            return {"secondary": 1, "bachelor": 3, "master": 4}[value]
        level = int(value)
        if not 0 <= level <= 5:
            raise ValueError("min_degree must be between 0 and 5")
        return level

    def criteria_of(self, job):
        job = job or {}
        title = job.get("title") or ""
        if job.get("job_id"):
            known = next((j for j in self.advisor.jobs if j["id"] == job["job_id"]), None)
            if known is None:
                raise ValueError(f"Unknown job_id: {job['job_id']}")
            must, nice = list(known["required"]), list(known["nice"])
            years, degree = known["min_years"], {"any": 0, "bachelor": 3, "master": 4}.get(known["education"], 0)
            title = title or known["title"]
        else:
            must = self.skill_ids(job.get("must"), "must-have skill")
            nice = self.skill_ids(job.get("nice"), "nice-to-have skill")
            try:
                years = float(job.get("min_years") or 0)
            except (TypeError, ValueError):
                raise ValueError("min_years must be a number")
            degree = self.degree_level(job.get("min_degree"))
        if years < 0 or years > 40:
            raise ValueError("min_years must be between 0 and 40")
        languages = self.language_codes(job.get("languages"))
        text = job.get("text") or " ".join([title] + [self.names[s] for s in must + nice])
        return Criteria(tuple(must), tuple(nice), float(years), tuple(languages), degree, text), title

    # -------------------------------------------------------- one candidate
    def _read(self, cand, use_ocr):
        """(text, Reading, file info) of a candidate given as text or as a file."""
        data = cand.get("data")
        if data is not None:
            return self.analyzer.read_file(data, use_ocr, lenient=False)
        text = str(cand.get("text") or "")
        return text, self.analyzer.read(text, lenient=False), {"method": "text", "kind": "text", "pages": 1,
                                                                "ocr_confidence": None, "warnings": []}

    def _corrected(self, rd, corr):
        """(cv view, original read values or None). Corrections come from the recruiter and replace what was read."""
        implied = self.advisor.closure(rd.skills) - set(rd.skills)
        cv = SimpleNamespace(skills=sorted(set(rd.skills) | implied), years=rd.years,
                             languages=list(rd.parsed.languages), degree=rd.degree, explicit=set(rd.skills))
        if not corr:
            return cv, None
        original = {"skills": sorted(rd.skills), "years": rd.years, "languages": list(rd.parsed.languages),
                    "degree": rd.degree}
        if "skills" in corr:
            ids = self.skill_ids(corr["skills"])
            cv.explicit = set(ids)
            cv.skills = sorted(set(ids) | self.advisor.closure(ids))
        if "years" in corr:
            cv.years = None if corr["years"] is None else float(corr["years"])
        if "languages" in corr:
            cv.languages = self.language_codes(corr["languages"])
        if "degree" in corr or "education" in corr:
            cv.degree = self.degree_level(corr.get("degree", corr.get("education")))
        return cv, original

    def _describe(self, cand, index, rd, cv, original, info, contact):
        fallback = {k: cand.get(k) or "" for k in ("name", "email", "phone")}
        who = {k: contact.get(k) or fallback[k] for k in ("name", "email", "phone")}
        ident = cand.get("id") or cand.get("filename") or f"cv-{index + 1}"
        read = {"skills": [{"id": s, "name": self.names[s], "implied": s not in cv.explicit} for s in cv.skills],
                "years": cv.years, "years_source": rd.years_source,
                "degree": cv.degree, "degree_label": degree_label(cv.degree), "education": education_of(cv.degree),
                "languages": cv.languages, "experiences": rd.parsed.experiences}
        return {"id": str(ident), "filename": cand.get("filename"), "contact": who, "read": read,
                "confidence": rd.confidence, "reading": info, "corrected": original is not None,
                "original": original, "validated": bool(cand.get("validated"))}

    # ---------------------------------------------------------------- ranking
    def rank(self, job, candidates, lang="fr", use_model=True, use_ocr=True, actor=None):
        if lang not in _TEXT:
            lang = "fr"
        if not isinstance(candidates, list) or not candidates:
            raise ValueError("candidates must be a non-empty list")
        if len(candidates) > MAX_CANDIDATES:
            raise ValueError(f"At most {MAX_CANDIDATES} CVs per request")
        criteria, title = self.criteria_of(job)
        model = self.model if use_model and self.model is not None else None
        staged, unscored = [], []
        for i, cand in enumerate(candidates):
            if not isinstance(cand, dict):
                raise ValueError("each candidate must be an object")
            text, rd, info = self._read(cand, use_ocr)
            if not text.strip() or not (rd.parsed.looks_like_cv or rd.skills):
                why = "; ".join(info["warnings"]) or ("no text found" if not text.strip() else "does not look like a CV")
                unscored.append({"id": str(cand.get("id") or cand.get("filename") or f"cv-{i + 1}"),
                                 "filename": cand.get("filename"), "reason": why, "reading": info})
                continue
            cv, original = self._corrected(rd, cand.get("corrections"))
            staged.append((cand, i, text, rd, cv, original, info, extract_contact(text)))
        corpus = [blind_text(s[2], s[7]) for s in staged]
        ranked = []
        for n, (cand, i, text, rd, cv, original, info, contact) in enumerate(staged):
            seen = blind_text(text, contact)
            res = score_cv(cv, seen, criteria, corpus[:n] + corpus[n + 1:], lang, model, self.names)
            met, total, missing = criteria_summary(cv, criteria, lang, self.names)
            low = rd.to_verify if original is None else []
            ranked.append({**self._describe(cand, i, rd, cv, original, info, contact),
                           "score": res.score, "tier": res.tier, "level": TIER_LABELS[lang][res.tier],
                           "criteria_met": met, "criteria_total": total, "missing": missing,
                           "matched_must": [self.names[s] for s in res.matched_must],
                           "missing_must": [self.names[s] for s in res.missing_must],
                           "matched_nice": [self.names[s] for s in res.matched_nice],
                           "reasons": res.reasons, "components": res.components,
                           "to_verify": sorted(set(res.to_verify) | set(low)),
                           "keyword_score": keyword_baseline(seen, criteria, self.names)})
        ranked.sort(key=lambda r: (TIER_ORDER.get(r["tier"], 9), -r["score"], r["id"]))
        for pos, r in enumerate(ranked, 1):
            r["rank"] = pos
        counts = {t: sum(1 for r in ranked if r["tier"] == t) for t in TIER_ORDER}
        if self.audit is not None:
            self.audit.record("rank", actor=actor, job=title, candidates=len(candidates), scored=len(ranked),
                              unscored=len(unscored), corrected=sum(1 for r in ranked if r["corrected"]),
                              files=[hashlib.sha256(c["data"]).hexdigest()[:12] for c in candidates
                                     if isinstance(c, dict) and c.get("data")])
        return {
            "job": {"title": title, "must": [self.names[s] for s in criteria.must_skills],
                    "nice": [self.names[s] for s in criteria.nice_skills], "min_years": criteria.min_years,
                    "languages": list(criteria.languages), "min_degree": criteria.min_degree,
                    "min_degree_label": degree_label(criteria.min_degree)},
            "lang": lang, "model": {"used": model is not None, "meta": self.metrics if model is not None else None},
            "counts": counts, "ranking": ranked, "unscored": unscored,
            "notice": {"fr": "Le recruteur décide toujours : aucun refus automatique ; un CV écarté reste visible. "
                             "Le sexe, l'âge, l'adresse et la photo ne sont jamais lus ; le nom, l'e-mail et le "
                             "téléphone ne comptent jamais dans le score.",
                       "en": "The recruiter always decides: nothing is rejected automatically and a filtered-out CV stays "
                             "visible. Sex, age, address and photo are never read; name, e-mail and phone never count "
                             "in the score."}[lang],
        }
