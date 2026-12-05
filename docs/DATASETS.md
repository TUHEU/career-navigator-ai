# Data and training

## What is in the box
`services/career/data/career.json`: 70 skills (hand-curated names, learning weeks, prerequisites, related skills),
21 roles, 52 **synthetic** sample postings. It was written by hand (`scripts/extend_taxonomy.py`, which also checks every
reference, that prerequisites form no cycle, and that every skill/role alias belongs to exactly one skill/role — add new
aliases in its `ALIASES` table, not by editing the JSON) — it is **not scraped and not a labour-market statistic**.

## What "trained" means here
At image build time each service trains its small neural network(s) on data generated from rules plus noise
(job match: 20,000 candidate/job pairs; held-out error vs the rule is reported at `/api/models`). That proves the
pipeline works; it does **not** show the match probabilities reflect real hiring. Treat them as a ranking aid.

## Plugging in real data
This sandbox could not download datasets (the hosts are blocked), so you fetch them and run the scripts locally.

1. **ESCO** (EU occupation/skill classification, free, includes French) —
   https://esco.ec.europa.eu/en/use-esco/download → "classification, English, CSV".
   ```bash
   python scripts/ingest_esco.py --dir ./ESCO_csv --isco 25,35,133 --max-roles 40
   ```
   Adds ICT occupations as roles, their essential skills as required skills, co-occurring skills as "related",
   and one posting per role. Curated entries always win. It expects the standard v1.1/1.2 column names and stops with
   a message if one differs. Tested here only on small hand-made files in that layout, **not on the real ESCO download**.
2. **Job postings CSV** (your platform's own export, or a public dump such as the Kaggle LinkedIn/Indeed sets — check licence):
   ```bash
   python scripts/ingest_postings_csv.py --csv postings.csv --title-col title --desc-col description --city-col location
   ```
   Skills are read from the text with the platform's alias lexicon; postings with < 2 known skills are skipped.
3. Retrain: rebuild the career image (`docker compose build career`) or run with `RETRAIN=1`.

Caveats: after a large ESCO import the offline chat assistant's intent model should be re-trained too (restart `brain`;
its offline model is rebuilt from the services' lexicon on first use); very long alias lists can produce false skill matches, so review
`/api/career/cv/analyze` output on a few real CVs. Real *outcome* labels (who was hired) are the one thing that would make
the match probabilities trustworthy — if Career Navigator records applications and results, that is the dataset
to train on next.

## Your own sample CV check
Run a handful of real (consented, anonymised) CVs through `/api/career/cv/analyze` and read the `skills` it found:
missing skills mean a missing alias in `career.json`; wrong ones mean an alias too generic.
