"""Train the recruiter ranking model and save it as a custom weights file.

    python scripts/train_ranker.py --sample annotated_sample.json     # write an example of the input layout
    python scripts/train_ranker.py --data annotated.json              # learn from YOUR recruiter's decisions
    python scripts/train_ranker.py                                     # generated CVs (demo only)

Then point the career service at the file:  RANKER_WEIGHTS=/path/to/ranker_custom.json

Input layout (--data): a list of jobs, each with the CVs the recruiter judged ::

    [{"job": {"name": "Backend dev", "must": ["Python", "Docker"], "nice": ["Git"], "min_years": 2,
              "languages": ["fr"], "min_degree": 3, "text": "job description (optional)"},
      "cvs": [{"id": "c1", "text": "the CV text", "label": 1}, ...]}]       # label: 1 hired/shortlisted, 0 refused

The first 70 % of each job's CVs train the model and the rest measure it. It refuses to overwrite anything when
there are fewer than 50 training CVs or when only one outcome is present. Only the explained criteria are learned
(skills, experience, languages, degree, closeness to the job text), never a name, e-mail, phone, sex, age,
address or photo. Past decisions can carry the recruiter's own preferences: read the printed weights.
"""
import argparse
import json
import sys

import _career
from domains import rank_eval


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", help="JSON file of CVs annotated by a recruiter (default: generated CVs)")
    ap.add_argument("--cvs-per-job", type=int, default=40)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default=str(_career.DEFAULT_WEIGHTS))
    ap.add_argument("--sample", metavar="FILE", help="write a small example of the --data layout and exit")
    args = ap.parse_args()
    advisor, analyzer, _ = _career.load()

    if args.sample:
        data = rank_eval.make_dataset(advisor, cvs_per_job=3, seed=args.seed, jobs=2)
        for e in data:
            for cv in e["cvs"]:
                cv.pop("gold", None)
        with open(args.sample, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1, ensure_ascii=False)
        print("wrote", args.sample)
        return 0

    if args.data:
        with open(args.data, encoding="utf-8") as fh:
            dataset, source = json.load(fh), "annotated"
    else:
        dataset, source = rank_eval.make_dataset(advisor, args.cvs_per_job, args.seed), "synthetic"
    try:
        model, metrics = rank_eval.fit(advisor, analyzer, dataset, source, args.seed)
    except ValueError as e:
        print("Refused: %s. Nothing was saved." % e, file=sys.stderr)
        return 1
    model.save(args.out)
    print(json.dumps({"saved": args.out, **metrics}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
