"""Generated, annotated CVs plus the measurements and the training of the ranking model.

Everything generated here is SYNTHETIC: the CVs are written from templates over the career taxonomy and the
"recruiter judgement" is a simulated recruiter (hidden preferences plus noise). It shows that training and
measuring work end to end; it says nothing about real CVs. Replace it with CVs annotated by a real recruiter
(same JSON layout) to get real figures.

Layout of a dataset: a list of jobs ::

    {"job": {"name", "must": [skill ids], "nice": [skill ids], "min_years", "languages": ["fr"], "min_degree": 0-5, "text"},
     "cvs": [{"id", "text", "label": 1 (shortlisted / hired) or 0 (refused),
              "gold": {"skills", "years", "degree", "languages"}   <- optional, only to measure the reading}]}
"""
from __future__ import annotations

import io
import random
from datetime import date

from .contact import extract_contact
from .ranker_model import train
from .ranking import Ranker, blind_text, keyword_baseline, parts_of, score_cv

TODAY = date(2026, 11, 21)
MIN_REAL_SAMPLES = 50
MONTHS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août", "Septembre", "Octobre",
          "Novembre", "Décembre"]
EMPLOYERS = ["Société Alpha", "Groupe Bravo", "Cabinet Delta", "Entreprise Sigma", "Agence Orion", "Atelier Nova",
             "Compagnie Kilimandjaro", "Studio Baobab", "Bureau Équateur", "Maison Sahel"]
FIRST_NAMES = ["Alice", "Brice", "Carine", "Didier", "Estelle", "Franck", "Grâce", "Hervé", "Ines", "Joël"]
LAST_NAMES = ["Mbarga", "Nkoulou", "Tchamba", "Fotso", "Essomba", "Ngono", "Kamga", "Biyong", "Atangana", "Eto"]
CITIES = ["Douala", "Yaoundé", "Bafoussam", "Garoua", "Limbé", "Kribi"]
DEGREE_LINES = {1: "Baccalauréat série D", 2: "BTS en informatique de gestion", 3: "Licence en informatique",
                4: "Master en génie logiciel", 5: "Doctorat en sciences"}


# ------------------------------------------------------------------ generator
def _alias(rnd, advisor, skill):
    s = advisor.skills[skill]
    options = [a for a in s["aliases"] if len(a) > 2 and a.isascii()] or [s["name"]]
    return rnd.choice(options)


def _month_label(index):
    year, month = divmod(index, 12)
    return "%s %d" % (MONTHS[month], year)


def _jobs_held(rnd, title, years, today_index, mission):
    months = int(round(years * 12))
    if months <= 0:
        return [], 0.0
    count = min(rnd.randint(1, 3), max(1, months // 6))
    cuts = sorted(rnd.sample(range(1, months), count - 1)) if count > 1 and months > count else []
    lengths = [b - a for a, b in zip([0] + cuts, cuts + [months])]
    end = today_index - rnd.choice([0, 0, 0, 2, 5])
    lines = []
    for length in lengths:                      # newest job first
        start = end - length
        label_end = "Présent" if end == today_index else _month_label(end)
        lines.append("%s - %s\n%s - %s\nMissions : %s." % (title, rnd.choice(EMPLOYERS), _month_label(start),
                                                           label_end, mission()))
        end = start - rnd.randint(1, 4)
    return lines, sum(lengths) / 12.0


def _pick(rnd, names, p):
    return [n for n in names if rnd.random() < p]


def make_cv(rnd, advisor, job, title, today, serial):
    """One generated CV: ``(text, gold)``."""
    level = rnd.random()                         # how good a candidate this is
    must = _pick(rnd, job["must"], 0.35 + 0.65 * level)
    nice = _pick(rnd, job["nice"], 0.1 + 0.7 * level)
    pool = [s for s in advisor.skills if s not in job["must"] + job["nice"]]
    skills = sorted(set(must + nice + rnd.sample(pool, rnd.randint(1, 3))))
    years = rnd.choice([0, 1, 2, 3, 4, 6, 8, 11]) if rnd.random() < 0.5 + 0.4 * level else rnd.choice([0, 1, 2])
    mission = lambda: ", ".join(_alias(rnd, advisor, s) for s in rnd.sample(skills, min(len(skills), 3)))
    held, real_years = _jobs_held(rnd, title, years, today.year * 12 + today.month - 1, mission)
    degree = rnd.choice([0, 1, 2, 2, 3, 3, 4, 5]) if rnd.random() < 0.3 + 0.6 * level else rnd.choice([0, 1, 2])
    languages = ["fr"] + (["en"] if rnd.random() < 0.25 + 0.5 * level else [])
    name = "%s %s" % (rnd.choice(FIRST_NAMES), rnd.choice(LAST_NAMES))
    parts = [name, "%s, Cameroun" % rnd.choice(CITIES), "",
             "PROFIL", "Candidat motivé, rigoureux et curieux, disponible rapidement.", ""]
    if held:
        parts += ["EXPÉRIENCE PROFESSIONNELLE"] + held + [""]
    if degree:
        parts += ["FORMATION", "%s, Université de %s, %d - %d" % (DEGREE_LINES[degree], rnd.choice(CITIES),
                                                                 today.year - 8, today.year - 5), ""]
    parts += ["COMPÉTENCES", ", ".join(_alias(rnd, advisor, s) for s in skills), "", "LANGUES",
              "Français (langue maternelle)"]
    if "en" in languages:
        parts.append("Anglais (courant)")
    return "\n".join(parts), {"skills": skills, "years": round(real_years, 1), "degree": degree, "languages": languages}


def _share(have, want):
    return len([w for w in want if w in have]) / float(len(want)) if want else 1.0


def judge(rnd, job, gold):
    """Simulated recruiter decision (1 = shortlist): hidden preferences plus noise."""
    must, nice = _share(gold["skills"], job["must"]), _share(gold["skills"], job["nice"])
    years = min(gold["years"] / float(job["min_years"]), 1.0) if job["min_years"] else 1.0
    lang = _share(gold["languages"], job["languages"])
    degree = min(gold["degree"] / float(job["min_degree"]), 1.0) if job["min_degree"] else 1.0
    appeal = 0.30 * must + 0.15 * nice + 0.30 * years + 0.15 * lang + 0.10 * degree + rnd.gauss(0.0, 0.07)
    return 1 if (appeal >= 0.72 and must >= 0.5) else 0


def make_dataset(advisor, cvs_per_job=40, seed=7, today=None, jobs=12):
    """Generated dataset over ``jobs`` of the taxonomy's postings (deterministic for a given seed)."""
    rnd, today = random.Random(seed), today or TODAY
    chosen = [advisor.jobs[i] for i in range(0, len(advisor.jobs), max(1, len(advisor.jobs) // jobs))][:jobs]
    dataset = []
    for k, j in enumerate(chosen):
        job = {"name": j["title"], "must": list(j["required"]), "nice": list(j["nice"]),
               "min_years": max(j["min_years"], 1) if k % 3 else j["min_years"],
               "languages": ["fr"] if k % 2 == 0 else ["fr", "en"],
               "min_degree": {"any": 0, "bachelor": 3, "master": 4}.get(j["education"], 0),
               "text": "Nous recrutons un %s. Competences : %s." % (
                   j["title"], ", ".join(advisor.skills[s]["name"] for s in j["required"] + j["nice"]))}
        cvs = []
        for serial in range(1, cvs_per_job + 1):
            text, gold = make_cv(rnd, advisor, job, j["title"], today, serial)
            cvs.append({"id": "%s-%03d" % (j["id"], serial), "text": text, "gold": gold, "label": judge(rnd, job, gold)})
        dataset.append({"job": job, "cvs": cvs})
    return dataset


# ------------------------------------------------------------------- metrics
def micro_prf(pairs):
    tp = pred_total = gold_total = 0
    for gold, predicted in pairs:
        gold, predicted = set(gold), set(predicted)
        tp, pred_total, gold_total = tp + len(gold & predicted), pred_total + len(predicted), gold_total + len(gold)
    p, r = tp / pred_total if pred_total else 0.0, tp / gold_total if gold_total else 0.0
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0}


def auc(scores, labels):
    """Chance that a shortlisted CV is scored above a refused one (0.5 = no better than chance)."""
    pos = [s for s, y in zip(scores, labels) if y]
    neg = [s for s, y in zip(scores, labels) if not y]
    if not pos or not neg:
        return None
    return sum(1.0 if p > n else 0.5 if p == n else 0.0 for p in pos for n in neg) / (len(pos) * len(neg))


def precision_at_k(scores, labels, k):
    order = sorted(range(len(scores)), key=lambda i: (-scores[i], i))[:k]
    return sum(1 for i in order if labels[i]) / float(len(order)) if order else None


def _mean(values):
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), 3) if values else None


def split_dataset(dataset, train_ratio=0.7):
    """Per job, the first CVs train the model and the others test it (never the same CV twice)."""
    train_set, test_set = [], []
    for e in dataset:
        cut = int(len(e["cvs"]) * train_ratio)
        train_set.append({"job": e["job"], "cvs": e["cvs"][:cut]})
        test_set.append({"job": e["job"], "cvs": e["cvs"][cut:]})
    return train_set, test_set


# ------------------------------------------------------------------- scoring
def _score_entry(ranker, entry, model=None, today=TODAY):
    """[(ScoreResult, text)] for every CV of a dataset entry, scored the way /rank does it."""
    criteria, _ = ranker.criteria_of(entry["job"])
    staged = []
    for cv in entry["cvs"]:
        rd = ranker.analyzer.read(cv["text"], today=today, lenient=False)
        view, _orig = ranker._corrected(rd, None)
        staged.append((view, blind_text(cv["text"], extract_contact(cv["text"]))))
    out = []
    for n, (view, seen) in enumerate(staged):
        corpus = [s for m, (_, s) in enumerate(staged) if m != n][:15]
        out.append((score_cv(view, seen, criteria, corpus, "en", model, ranker.names), seen, criteria))
    return out


def training_samples(ranker, dataset):
    samples = []
    for entry in dataset:
        for (res, _, _), cv in zip(_score_entry(ranker, entry), entry["cvs"]):
            samples.append((parts_of(res), cv["label"]))
    return samples


def evaluate_extraction(ranker, dataset, today=TODAY):
    """How well the reading finds skills, years, degree and languages (against ``gold``)."""
    skills, languages, year_err, degree_ok = [], [], [], []
    for entry in dataset:
        for cv in entry["cvs"]:
            if "gold" not in cv:
                continue
            rd, gold = ranker.analyzer.read(cv["text"], today=today, lenient=False), cv["gold"]
            skills.append((gold["skills"], list(rd.skills)))
            languages.append((gold["languages"], rd.parsed.languages))
            year_err.append(abs((rd.years or 0.0) - gold["years"]))
            degree_ok.append(1.0 if rd.degree == gold["degree"] else 0.0)
    return {"cvs": len(skills), "skills": micro_prf(skills), "languages": micro_prf(languages),
            "years_mean_abs_error": _mean(year_err), "degree_accuracy": _mean(degree_ok)}


def evaluate_ranking(ranker, dataset, model=None, k=5):
    """AUC and precision@k of three scorers against the recruiter labels, averaged over the jobs:
    the naive keyword baseline, the explained rule-based score and the trained model."""
    per = {"keyword": ([], []), "rule": ([], []), "model": ([], [])}
    for entry in dataset:
        labels = [cv["label"] for cv in entry["cvs"]]
        rule = _score_entry(ranker, entry)
        scored = {"rule": [r.score for r, _, _ in rule],
                  "keyword": [keyword_baseline(s, c, ranker.names) for _, s, c in rule],
                  "model": [model.score(parts_of(r)) if model else r.score for r, _, _ in rule]}
        for method, scores in scored.items():
            per[method][0].append(auc(scores, labels))
            per[method][1].append(precision_at_k(scores, labels, k))
    report = {"jobs": len(dataset), "cvs": sum(len(e["cvs"]) for e in dataset), "k": k}
    for method, (aucs, precs) in per.items():
        report[method] = {"auc": _mean(aucs), "precision_at_k": _mean(precs)}
    return report


# ------------------------------------------------------------------ training
def _bare_ranker(advisor, analyzer):
    return Ranker(advisor, analyzer, None, {})


def fit(advisor, analyzer, dataset, source, seed=7):
    """(model, metrics): train on the first 70 % of each job's CVs, measure on the rest."""
    ranker = _bare_ranker(advisor, analyzer)
    train_set, test_set = split_dataset(dataset)
    samples = training_samples(ranker, train_set)
    labels = {label for _, label in samples}
    if source == "annotated" and (len(samples) < MIN_REAL_SAMPLES or labels != {0, 1}):
        raise ValueError("need at least %d training CVs with both shortlisted and refused candidates (got %d)"
                         % (MIN_REAL_SAMPLES, len(samples)))
    model = train(samples)
    model.meta.update(data=source, seed=seed, trained_on=len(samples))
    report = evaluate_ranking(ranker, test_set, model)
    metrics = {"data": source, "trained_on": len(samples), "test_cvs": report["cvs"], "weights": dict(
        zip(("must", "nice", "years", "languages", "degree", "similarity"), (round(w, 2) for w in model.weights))),
        "test_ranking": {m: report[m] for m in ("keyword", "rule", "model")},
        "note": ("Trained on generated CVs and a simulated recruiter: a demo. Retrain with "
                 "scripts/train_ranker.py --data <your annotated CVs>." if source == "synthetic" else
                 "Trained on the recruiter's own decisions; review the weights before relying on them.")}
    model.meta["test_auc_model"] = report["model"]["auc"]
    return model, metrics


def train_synthetic(advisor, analyzer, seed=7):
    return fit(advisor, analyzer, make_dataset(advisor, seed=seed), "synthetic", seed)


# ----------------------------------------------------------------------- OCR
def levenshtein(a, b):
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def cer(reference, hypothesis):
    """Character error rate of an OCR text (spaces and line breaks collapsed)."""
    reference, hypothesis = " ".join(reference.split()), " ".join(hypothesis.split())
    return levenshtein(reference, hypothesis) / float(len(reference)) if reference else 0.0


def evaluate_ocr(texts, font_path, sample=5):
    """Character error rate of Tesseract on tilted, noisy pages, with and without the clean-up.
    ``None`` when Tesseract is not installed."""
    from .cvfile import extract_text, ocr_available
    if not ocr_available():
        return None
    from PIL import Image, ImageDraw, ImageFont
    raw, clean = [], []
    for text in texts[:sample]:
        shown = "\n".join(text.splitlines()[:40])
        img = Image.new("RGB", (1500, 1900), "white")
        draw, font, y = ImageDraw.Draw(img), ImageFont.truetype(font_path, 26), 60
        for line in shown.splitlines():
            draw.text((80, y), line, fill="black", font=font)
            y += 40
        img = img.rotate(3.0, expand=True, fillcolor="white", resample=Image.BICUBIC)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        raw.append(cer(shown, extract_text(buf.getvalue(), clean_images=False).text))
        clean.append(cer(shown, extract_text(buf.getvalue(), clean_images=True).text))
    return {"pages": len(raw), "cer_without_cleaning": _mean(raw), "cer_with_cleaning": _mean(clean)}
