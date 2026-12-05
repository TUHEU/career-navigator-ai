"""Rank every CV of a folder for one job, without the web service, and write a CSV.

    python scripts/scan_folder.py resumes --must Python --must Docker --nice Git --min-years 2 --lang fr
    python scripts/scan_folder.py resumes --job-id j1 --limit 100 --out ranking.csv --pdf ranking.pdf

Reads PDF, Word, ODT, HTML, text and (with Tesseract) scans and photos. Useful to check the reading on a batch of
real CVs before using the service.
"""
import argparse
import os
import sys
import time

import _career
from domains.ranking import MAX_CANDIDATES
from domains.reports import csv_report, pdf_report

EXTENSIONS = (".pdf", ".docx", ".doc", ".odt", ".txt", ".html", ".htm", ".png", ".jpg", ".jpeg", ".tif", ".tiff",
              ".bmp", ".webp")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--job-id", help="use a posting of the taxonomy (e.g. j1) instead of --must/--nice")
    ap.add_argument("--title", default="")
    ap.add_argument("--must", action="append", default=[], help="required skill (repeat)")
    ap.add_argument("--nice", action="append", default=[], help="desired skill (repeat)")
    ap.add_argument("--min-years", type=float, default=0.0)
    ap.add_argument("--min-degree", default=0, help="0-5, secondary, bachelor or master")
    ap.add_argument("--lang", action="append", default=[], choices=["fr", "en"], help="required language (repeat)")
    ap.add_argument("--report-lang", default="fr", choices=["fr", "en"])
    ap.add_argument("--no-ocr", action="store_true")
    ap.add_argument("--out", default="cv_ranking.csv")
    ap.add_argument("--pdf", help="also write the PDF report here")
    args = ap.parse_args()

    files = sorted(os.path.join(d, n) for d, _, names in os.walk(args.folder) for n in names
                   if n.lower().endswith(EXTENSIONS))[:min(args.limit, MAX_CANDIDATES)]
    if not files:
        sys.exit("No CV found in %s" % args.folder)
    job = ({"job_id": args.job_id} if args.job_id else
           {"title": args.title, "must": args.must, "nice": args.nice, "min_years": args.min_years,
            "min_degree": args.min_degree, "languages": args.lang})
    _, _, ranker = _career.load()
    cands = []
    for path in files:
        with open(path, "rb") as fh:
            cands.append({"filename": os.path.basename(path), "data": fh.read()})
    started = time.time()
    result = ranker.rank(job, cands, args.report_lang, use_ocr=not args.no_ocr, actor="scan_folder")
    with open(args.out, "w", newline="", encoding="utf-8-sig") as fh:
        fh.write(csv_report(result))
    if args.pdf:
        with open(args.pdf, "wb") as fh:
            fh.write(pdf_report(result))
    print("%d CV in %.1f s -> %s | %s | not scored: %d" % (len(files), time.time() - started, args.out,
                                                            result["counts"], len(result["unscored"])))
    for u in result["unscored"]:
        print("  not scored: %s (%s)" % (u["filename"] or u["id"], u["reason"]))
    for r in result["ranking"][:10]:
        print("  %2d. %5.1f %%  %-12s %s  missing: %s" % (r["rank"], r["score"], r["level"],
                                                          r["contact"]["name"] or r["filename"], "; ".join(r["missing"]) or "-"))


if __name__ == "__main__":
    main()
