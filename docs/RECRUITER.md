# Recruiter ranking

The other direction of the career service: instead of "which jobs fit this person", **"which of these CVs fit this job"**.
It reads many CVs, compares each with the criteria of one job, and returns them ranked with an explained score and a
level. Web UI: the **Recruiter** tab. Code: `services/career/domains/{cvfile,cvparse,contact,ranking,rank_eval,reports}.py`.

## Rules (the recruiter decides)
* No automatic refusal. A CV that fails a **must-have** criterion is levelled **Écarté / Filtered out**, but stays in the list with the reasons.
* A value that could not be read is **"to verify"**, never counted as a failure. Each field comes with a confidence.
* Sex, age, address and photo are **never read**. Name, e-mail and phone are read **only to be displayed**; they are removed from the
  text before the closeness to the job description is computed, so they cannot change the score (a test checks it). A bare
  "30 ans" is never read as experience in this mode, because it can be an age.
* The recruiter can **correct** what was read (skills, years, education, languages), recalculate, and **validate**. The original reading stays
  available (`original`).
* Every ranking, export and CV read is written to the access log (`GET /api/career/audit`; `AUDIT_LOG=<file>` also appends it to a file).
  It stores counts, the job title, the caller (an API-key prefix, never the key) and a 12-character hash per file. Never CV content or file names.

## Files it can read
PDF (text layer; scanned or scrambled-font PDFs go through `pdftotext`, then OCR), Word `.docx`, `.doc` (needs `antiword`), LibreOffice `.odt`,
`.html`, `.txt`, and photos/scans PNG, JPEG, TIFF, BMP, WEBP (needs Tesseract). The real content is detected, not the extension.
The career Docker image installs Tesseract (French + English), poppler and antiword. Without them, text PDFs, `.docx`, `.odt`, `.html` and `.txt`
still work, and a scan returns a clear message (`GET /api/career/rank/capabilities` tells what is available).
OCR is slow (tens of seconds per scanned CV) and noisier: its confidence lowers every field's confidence.

## Score
Weights re-scaled over the criteria the job defines: must-have skills 40, nice-to-have 20, experience 15, languages 10, education 5,
closeness to the job description 10. Levels: **Strong ≥ 75**, **Medium ≥ 50**, **Weak** below, **Filtered out** (a must-have, a minimum number of years, a required
language or the minimum education is not met). By default the score comes from a small **trained model** (logistic regression on exactly those explained ratios,
so each criterion still shows its contribution); `use_model: false` gives the plain weighted score.
Skills a CV only implies (it lists Next.js, so React and JavaScript are assumed) count, and are flagged `implied`.

## Request
```json
POST /api/career/rank
{"job": {"title": "Backend developer", "must": ["Python", "Docker"], "nice": ["PostgreSQL", "Git"],
         "min_years": 2, "languages": ["fr"], "min_degree": "bachelor", "text": "optional job description"},
 "candidates": [{"id": "awa", "text": "...CV text..."},
                {"filename": "cv.pdf", "file_b64": "<base64>"},
                {"id": "jean", "text": "...", "corrections": {"skills": ["Python", "Docker"], "years": 4}, "validated": true}],
 "lang": "fr"}
```
`job` can also be `{"job_id": "j1"}` (a posting of the taxonomy). Skills are names or ids; `languages` are `fr` / `en`; `min_degree` is 0-5
(1 Bac, 2 Bac+2, 3 Licence, 4 Master/Ingénieur, 5 Doctorat) or `secondary|bachelor|master`. At most 50 CVs per request.
Each ranked item has: `rank, score, tier, level, criteria_met/criteria_total, missing[], reasons[], components{}, to_verify[], confidence{},
contact{name,email,phone}, read{skills,years,degree,languages,experiences}, reading{method,ocr_confidence,warnings}, corrected, original, validated`.
CVs that could not be read (or are not CVs) are in `unscored[]` with the reason.

`POST /api/career/rank/report` with `{"ranking": <the answer above>, "format": "pdf"}` returns the A4-landscape report: criteria, table ranked by level then score,
the reasons for each candidate, and the unscored applications. `"csv"` returns the same table as a spreadsheet.

## Training on your own decisions
The shipped model is trained on **generated CVs and a simulated recruiter**, so its figures prove the pipeline works, not that it ranks real CVs well.
```bash
python scripts/train_ranker.py --sample annotated_sample.json     # shows the input layout
python scripts/train_ranker.py --data annotated.json              # CVs + hired(1)/refused(0) decisions of your recruiter
RANKER_WEIGHTS=/path/to/services/career/models/ranker_custom.json  # tell the career service to use it
python scripts/eval_ranker.py --data annotated.json --weights services/career/models/ranker_custom.json
```
Training refuses to save anything with fewer than 50 training CVs or when only one outcome is present, and reports AUC / precision@k against plain
keyword matching on the held-out 30 %. Only the explained criteria are learned (never a name, contact, sex, age, address or photo), but past decisions can carry
the recruiter's own preferences: read the printed weights. `scripts/scan_folder.py <folder> --must Python --min-years 2` ranks a folder of CVs without the web service.

## Measured so far (generated CVs, `python scripts/eval_ranker.py`)
Ranking AUC: keywords ≈ 0.73, explained score ≈ 0.91, trained model ≈ 0.93; precision@5 0.82 / 0.95 / 0.98. Reading: skills F1 ≈ 0.99, languages 1.0, degree 1.0, years error 0.
These CVs are written from the same alias list the reader uses, so the reading numbers are an upper bound. Real CVs are not measured here: run `eval_ranker.py` on
your annotated CVs (and `scan_folder.py` on a few dozen real ones) before relying on it. Two-column layouts can mix line order; a CV without dated jobs has no years
detected (marked "to verify").
