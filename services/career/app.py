"""Career service: skill path (A*), study plan (GA), job match (neural net), CV analysis, and recruiter ranking."""
import asyncio
import base64
import binascii
import os
import shutil
from pathlib import Path

from domains.audit import AuditLog
from domains.career import CareerAdvisor
from domains.cv import CvAnalyzer
from domains.cvfile import MAX_BYTES, ocr_available
from domains.ranking import MAX_CANDIDATES, Ranker
from domains.reports import csv_report, pdf_report
from fastapi import Request
from fastapi.responses import JSONResponse, Response
from svc.base import make_service, num

MODEL_DIR = Path(os.environ.get("MODEL_DIR", Path(__file__).parent / "models"))
EDU = ("secondary", "bachelor", "master")
MAX_REPORT_BYTES = 8_000_000


def decode_file(b64, label):
    try:
        data = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError, TypeError):
        raise ValueError(f"{label}: file_b64 is not valid base64")
    if len(data) > MAX_BYTES:
        raise ValueError(f"{label}: file larger than {MAX_BYTES // 1024 // 1024} MB")
    return data


def create_app(model_dir=MODEL_DIR, retrain=None):
    retrain = os.environ.get("RETRAIN") == "1" if retrain is None else retrain
    app = make_service("career")
    career = CareerAdvisor.build(model_dir, retrain)
    cv = CvAnalyzer(career)
    audit = AuditLog(os.environ.get("AUDIT_LOG"))
    ranker = Ranker.build(career, cv, model_dir, retrain, os.environ.get("RANKER_WEIGHTS") or None, audit)
    app.state.career, app.state.ranker, app.state.audit = career, ranker, audit
    post = app.post_json

    def actor(request):
        return request.headers.get("x-client-id") or "internal"

    async def body_of(request):
        try:
            b = await request.json()
            return b if isinstance(b, dict) else {}
        except Exception:
            return {}

    @app.get("/meta")
    def meta():
        return career.public_meta()

    @app.get("/lexicon")
    def lexicon():
        return {"skills": career.skills, "roles": career.roles}

    @app.get("/models")
    def models():
        m = {k: v for k, v in career.metrics.items() if k not in ("vocab", "intents", "questions", "linear_scorer")}
        return {**m, "linear_scorer": career.metrics.get("linear_scorer"), "recruiter_ranker": ranker.metrics}

    post("/path", lambda b: career.learning_path(b.get("have") or [], b.get("role")))
    post("/plan", lambda b: career.study_plan(b.get("have") or [], num(b, "weeks", 8, 1, 104)))
    post("/match", lambda b: career.match(
        b.get("have") or [], num(b, "years", 0, 0, 40),
        b.get("education") if b.get("education") in EDU else "bachelor"))
    post("/cv/analyze", lambda b: cv.analyze(
        b.get("text"), None if b.get("years") is None else num(b, "years", 0, 0, 40),
        b.get("education") if b.get("education") in EDU else None))

    @app.post("/cv/upload")
    async def upload(request: Request):
        """Raw body = a CV file (PDF, Word, ODT, HTML, text, PNG/JPEG scan), max 5 MB."""
        data = await request.body()
        if len(data) > 5_000_000:
            return JSONResponse({"error": "file too large (5 MB max)"}, status_code=413)
        try:
            out = await asyncio.to_thread(cv.analyze_file, data)
            audit.record("read_cv", actor=actor(request), method=out["reading"]["method"], size=len(data))
            return JSONResponse(out)
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)

    # ------------------------------------------------------- recruiter side
    @app.get("/rank/capabilities")
    def capabilities():
        return {"formats": ["pdf", "docx", "doc", "odt", "html", "txt", "png", "jpg"],
                "ocr": ocr_available(), "antiword": shutil.which("antiword") is not None,
                "pdftotext": shutil.which("pdftotext") is not None, "max_cvs_per_request": MAX_CANDIDATES,
                "model": ranker.metrics.get("data")}

    @app.post("/rank")
    async def rank(request: Request):
        """Rank CVs for one job. Body: {job, candidates: [{id?, filename?, text | file_b64, corrections?,
        validated?, name?, email?, phone?}], lang?, use_model?, use_ocr?}."""
        b = await body_of(request)
        try:
            cands = b.get("candidates")
            if not isinstance(cands, list):
                raise ValueError("candidates must be a list")
            prepared = []
            for i, c in enumerate(cands):
                if not isinstance(c, dict):
                    raise ValueError("each candidate must be an object")
                c = dict(c)
                if c.get("file_b64"):
                    c["data"] = decode_file(c["file_b64"], c.get("filename") or f"candidate {i + 1}")
                elif not str(c.get("text") or "").strip():
                    raise ValueError(f"candidate {i + 1}: give 'text' or 'file_b64'")
                c.pop("file_b64", None)
                prepared.append(c)
            out = await asyncio.to_thread(ranker.rank, b.get("job"), prepared, b.get("lang", "fr"),
                                          b.get("use_model") is not False, b.get("use_ocr") is not False,
                                          actor(request))
            return JSONResponse(out)
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)

    @app.post("/rank/report")
    async def rank_report(request: Request):
        """Body: {ranking: <the answer of /rank>, format: 'pdf' | 'csv'} -> the file."""
        raw = await request.body()
        if len(raw) > MAX_REPORT_BYTES:
            return JSONResponse({"error": "report request too large"}, status_code=413)
        b = await body_of(request)
        result, fmt = b.get("ranking"), b.get("format", "pdf")
        if not (isinstance(result, dict) and isinstance(result.get("ranking"), list) and isinstance(result.get("job"), dict)):
            return JSONResponse({"error": "ranking must be the answer of /rank"}, status_code=400)
        if fmt not in ("pdf", "csv"):
            return JSONResponse({"error": "format must be pdf or csv"}, status_code=400)
        try:
            if fmt == "pdf":
                data, media, name = await asyncio.to_thread(pdf_report, result), "application/pdf", "ranking.pdf"
            else:
                data, media, name = csv_report(result).encode("utf-8-sig"), "text/csv; charset=utf-8", "ranking.csv"
        except (KeyError, TypeError, ValueError):
            return JSONResponse({"error": "ranking is not in the format returned by /rank"}, status_code=400)
        audit.record("export", actor=actor(request), format=fmt, job=result["job"].get("title"),
                     candidates=len(result["ranking"]))
        return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/audit")
    def audit_log(limit: int = 100):
        return {"entries": audit.recent(max(1, min(limit, 500)))}
    return app


app = create_app() if os.environ.get("AUTOSTART", "1") == "1" else None
