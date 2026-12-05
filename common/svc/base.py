"""Tiny helper shared by every microservice: JSON POST routes, error mapping, /health, internal token."""
from __future__ import annotations

import datetime
import logging
import os
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

log = logging.getLogger("svc")


class NotFound(Exception):
    """Raise from a handler for a missing (or not-yours) record: answered as HTTP 404 with the message."""


def num(body, key, default, lo=None, hi=None):
    v = body.get(key, default)
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"'{key}' must be a number")
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        raise ValueError(f"'{key}' must be between {lo} and {hi}")
    return v


def hour_of(body):
    if body.get("hour") is None:
        n = datetime.datetime.now()
        return n.hour + n.minute / 60
    return num(body, "hour", 12, 0, 24)


def make_service(name: str, version: str = "1.0") -> FastAPI:
    """FastAPI app with /health and an optional shared-secret check (INTERNAL_TOKEN)."""
    app = FastAPI(title=name, version=version)
    started = time.time()
    token = os.environ.get("INTERNAL_TOKEN", "")

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if token and request.url.path != "/health" and request.headers.get("x-internal-token") != token:
            return JSONResponse({"error": "forbidden"}, status_code=403)
        return await call_next(request)

    @app.get("/health")
    def health():
        return {"service": name, "status": "ok", "version": version, "uptime_s": round(time.time() - started, 1)}

    def post(rule, fn):
        async def view(request: Request):
            try:
                body = await request.json()
                if not isinstance(body, dict):
                    body = {}
            except Exception:
                body = {}
            try:
                return JSONResponse(fn(body))
            except ValueError as e:
                return JSONResponse({"error": str(e)}, status_code=400)
            except NotFound as e:
                return JSONResponse({"error": str(e) or "not found"}, status_code=404)
            except Exception:                       # never leak a stack trace to callers
                log.exception("unhandled error in %s", rule)
                return JSONResponse({"error": "internal error"}, status_code=500)
        view.__name__ = "api_" + rule.strip("/").replace("/", "_")
        app.add_api_route(rule, view, methods=["POST"])

    app.post_json = post          # type: ignore[attr-defined]
    return app
