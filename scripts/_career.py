"""Shared set-up for the recruiter scripts: put the career service on the import path and build its objects."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "common"), str(ROOT / "services" / "career")]

from domains.career import CareerAdvisor  # noqa: E402
from domains.cv import CvAnalyzer  # noqa: E402
from domains.ranking import Ranker  # noqa: E402

MODEL_DIR = ROOT / "services" / "career" / "models"
DEFAULT_WEIGHTS = MODEL_DIR / "ranker_custom.json"


def load(weights=None):
    """(advisor, analyzer, ranker); ``weights`` is a custom model file (see train_ranker.py)."""
    advisor = CareerAdvisor.build(MODEL_DIR)
    analyzer = CvAnalyzer(advisor)
    return advisor, analyzer, Ranker.build(advisor, analyzer, MODEL_DIR, weights_path=weights)
