"""Measure the recruiter side: how well CVs are read and how well they are ranked.

    python scripts/eval_ranker.py                          # generated CVs (a self-check, not real quality)
    python scripts/eval_ranker.py --data annotated.json    # your annotated CVs (layout: see train_ranker.py)
    python scripts/eval_ranker.py --font C:/Windows/Fonts/arial.ttf   # also OCR error rate (needs Tesseract)

Ranking is reported as AUC and precision@k for three scorers: plain keyword matching, the explained rule-based
score, and the trained model. AUC 0.5 is chance, 1.0 is perfect. Extraction needs a "gold" entry per CV.
"""
import argparse
import json

import _career
from domains import rank_eval


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data")
    ap.add_argument("--weights", help="custom model file (default: the shipped model)")
    ap.add_argument("--font", help="TrueType font file, to measure OCR on tilted noisy pages")
    ap.add_argument("--cvs-per-job", type=int, default=40)
    ap.add_argument("--seed", type=int, default=11)
    args = ap.parse_args()
    advisor, analyzer, ranker = _career.load(args.weights)
    if args.data:
        with open(args.data, encoding="utf-8") as fh:
            dataset = json.load(fh)
    else:
        dataset = rank_eval.make_dataset(advisor, args.cvs_per_job, args.seed)
    out = {"data": "annotated" if args.data else "synthetic (generated)", "model": ranker.metrics.get("data"),
           "extraction": rank_eval.evaluate_extraction(ranker, dataset),
           "ranking": rank_eval.evaluate_ranking(ranker, dataset, ranker.model)}
    if args.font:
        texts = [cv["text"] for e in dataset for cv in e["cvs"]]
        out["ocr"] = rank_eval.evaluate_ocr(texts, args.font) or "Tesseract is not installed"
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
