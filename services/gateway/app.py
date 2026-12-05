"""Public gateway: one URL for the web UI and for Career Navigator's own backends.

* API-key auth (API_KEYS=key1,key2; empty = open, for local development only)
* per-client rate limit, CORS allow-list, request-size cap
* routes /api/* to the domain services; /api/chat* to the brain
* keeps the original AI Hub URL scheme (/api/trip/route, /api/career/match, ...) and adds /api/career/cv/*
"""
import hmac
import logging
import os
import time
from collections import defaultdict, deque
from pathlib import Path

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

log = logging.getLogger("gateway")
STATIC = Path(__file__).parent / "static"
MAX_BODY = 6_000_000
MAX_RANK_BODY = 40_000_000          # a batch of CV files (base64 in JSON) is much bigger than a chat message

POST_ROUTES = {                     # public path -> (service, internal path)
    "/api/chat": ("brain", "/chat"),
    "/api/trip/route": ("trip", "/route"), "/api/trip/plan": ("trip", "/plan"),
    "/api/trip/departure": ("trip", "/departure"), "/api/trip/nearest": ("trip", "/nearest"),
    "/api/trip/journey": ("trip", "/journey"), "/api/trip/journey/plan": ("trip", "/journey/plan"),
    "/api/trip/journey/departure": ("trip", "/journey/departure"), "/api/trip/journey/nearest": ("trip", "/journey/nearest"),
    "/api/trip/places/search": ("trip", "/places/search"), "/api/trip/places/get": ("trip", "/places/get"),
    "/api/trip/places/recommend": ("trip", "/places/recommend"),
    "/api/trips/create": ("trip", "/trips/create"), "/api/trips/list": ("trip", "/trips/list"), "/api/trips/get": ("trip", "/trips/get"),
    "/api/trips/update": ("trip", "/trips/update"), "/api/trips/delete": ("trip", "/trips/delete"), "/api/trips/share": ("trip", "/trips/share"),
    "/api/trips/optimize": ("trip", "/trips/optimize"), "/api/trips/shared": ("trip", "/trips/shared"),
    "/api/career/path": ("career", "/path"), "/api/career/plan": ("career", "/plan"),
    "/api/career/match": ("career", "/match"), "/api/career/cv/analyze": ("career", "/cv/analyze"),
    "/api/career/cv/upload": ("career", "/cv/upload"),
    "/api/career/rank": ("career", "/rank"), "/api/career/rank/report": ("career", "/rank/report"),
    "/api/health/triage": ("health", "/triage"), "/api/health/questions": ("health", "/questions"),
    "/api/queue/recommend": ("queue", "/recommend"), "/api/queue/schedule": ("queue", "/schedule"),
    "/api/queue/tune": ("queue", "/tune"),
}


def create_app(client=None, env=None):
    e = env if env is not None else os.environ
    urls = {"trip": e.get("TRIP_URL", "http://trip:8000"), "career": e.get("CAREER_URL", "http://career:8000"),
            "health": e.get("HEALTH_URL", "http://health:8000"), "queue": e.get("QUEUE_URL", "http://queue:8000"),
            "brain": e.get("BRAIN_URL", "http://brain:8000")}
    keys = [k.strip() for k in e.get("API_KEYS", "").split(",") if k.strip()]
    limit = int(e.get("RATE_LIMIT_PER_MIN", "120"))
    token = e.get("INTERNAL_TOKEN", "")
    origins = [o.strip() for o in e.get("CORS_ORIGINS", "").split(",") if o.strip()]
    enable_ui = e.get("ENABLE_UI", "1") == "1"
    http = client or httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=5.0))
    inner = {"x-internal-token": token} if token else {}

    app = FastAPI(title="Career Navigator AI gateway", version="1.0")
    if origins:
        app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST", "DELETE"],
                           allow_headers=["Content-Type", "X-API-Key", "Authorization"], max_age=600)
    hits = defaultdict(deque)

    def client_id(request):
        k = request.headers.get("x-api-key") or ""
        return "k:" + k[:8] if k else "ip:" + (request.client.host if request.client else "?")

    @app.middleware("http")
    async def protect(request: Request, call_next):
        path = request.url.path
        if path.startswith("/api/") and request.method != "OPTIONS":
            if keys:
                given = request.headers.get("x-api-key") or request.headers.get("authorization", "").removeprefix("Bearer ").strip()
                if not any(hmac.compare_digest(given, k) for k in keys):
                    return JSONResponse({"error": "missing or invalid API key"}, status_code=401)
            q = hits[client_id(request)]
            now = time.time()
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= limit:
                return JSONResponse({"error": "rate limit exceeded, retry in a minute"}, status_code=429,
                                    headers={"Retry-After": "60"})
            q.append(now)
            if int(request.headers.get("content-length") or 0) > (MAX_RANK_BODY if path.startswith("/api/career/rank") else MAX_BODY):
                return JSONResponse({"error": "request too large"}, status_code=413)
            if len(hits) > 10000:                      # bound memory
                for k in [k for k, v in hits.items() if not v][:5000]:
                    hits.pop(k, None)
        return await call_next(request)

    async def forward(service, path, request, method="POST"):
        body = await request.body() if method == "POST" else None
        headers = {**inner, "x-client-id": client_id(request)}      # who is asking, for the CV access log
        if request.headers.get("content-type"):
            headers["content-type"] = request.headers["content-type"]
        try:
            r = await http.request(method, urls[service].rstrip("/") + path, content=body, headers=headers)
        except httpx.HTTPError:
            log.warning("upstream %s unreachable", service)
            return JSONResponse({"error": f"{service} service is unavailable"}, status_code=502)
        extra = {"content-disposition": r.headers["content-disposition"]} if "content-disposition" in r.headers else {}
        return Response(r.content, status_code=r.status_code, headers=extra,
                        media_type=r.headers.get("content-type", "application/json"))

    def register(public, service, path):
        async def view(request: Request):
            return await forward(service, path, request)
        view.__name__ = "route_" + public.strip("/").replace("/", "_")
        app.add_api_route(public, view, methods=["POST"])
    for pub, (svc, path) in POST_ROUTES.items():
        register(pub, svc, path)

    @app.post("/api/chat/stream")
    async def chat_stream(request: Request):
        body = await request.body()
        try:
            req = http.build_request("POST", urls["brain"] + "/chat/stream", content=body,
                                     headers={**inner, "content-type": "application/json"})
            up = await http.send(req, stream=True)
        except httpx.HTTPError:
            return JSONResponse({"error": "brain service is unavailable"}, status_code=502)
        if up.status_code != 200:
            data = await up.aread()
            await up.aclose()
            return Response(data, status_code=up.status_code, media_type="application/json")

        async def gen():
            try:
                async for chunk in up.aiter_raw():
                    yield chunk
            finally:
                await up.aclose()
        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.delete("/api/chat/{sid}")
    async def end_session(sid: str, request: Request):
        return await forward("brain", f"/session/{sid}", request, method="DELETE")

    @app.get("/api/trip/network")
    async def trip_network(request: Request):
        """The national road graph (geometry) for the map."""
        return await forward("trip", "/network", request, method="GET")

    @app.get("/api/career/rank/capabilities")
    async def rank_capabilities(request: Request):
        return await forward("career", "/rank/capabilities", request, method="GET")

    @app.get("/api/career/audit")
    async def cv_audit(request: Request):
        """Access log of CV processing (no CV content)."""
        q = request.url.query
        return await forward("career", "/audit" + ("?" + q if q else ""), request, method="GET")

    async def get_json(service, path):
        try:
            r = await http.get(urls[service].rstrip("/") + path, headers=inner, timeout=10.0)
            r.raise_for_status()
            return r.json()
        except (httpx.HTTPError, ValueError):
            return None

    @app.get("/api/meta")
    async def meta():
        trip, career, health, queue = [await get_json(s, "/meta") for s in ("trip", "career", "health", "queue")]
        if None in (trip, career, health, queue):
            return JSONResponse({"error": "a service is unavailable"}, status_code=502)
        return {"places": trip["places"], "edges": trip["edges"], "national": trip.get("national"), "career": career, "health": health, "queue": queue,
                "examples": ["Fastest way from Bastos to Mvan at 8am", "I know Python and Git",
                             "How do I become an Odoo developer?", "Which jobs fit me?",
                             "What should I learn in 8 weeks?", "I have fever and cough",
                             "Nearest hospital to Mokolo", "Which counter for registration?"]}

    @app.get("/api/models")
    async def models():
        """Metrics of the trained neural networks (keys match what the web UI expects)."""
        out = {}
        for key, svc in (("traffic", "trip"), ("career", "career"), ("health", "health"), ("queue", "queue")):
            m = await get_json(svc, "/models")
            if m is None:
                return JSONResponse({"error": f"{svc} service is unavailable"}, status_code=502)
            out[key] = m
        return out

    @app.get("/api/status")
    async def status():
        out = {}
        for s, u in urls.items():
            try:
                r = await http.get(u.rstrip("/") + "/health", timeout=3.0)
                out[s] = "ok" if r.status_code == 200 else f"http {r.status_code}"
            except httpx.HTTPError:
                out[s] = "down"
        brain = await get_json("brain", "/status")
        return {"services": out, "all_ok": all(v == "ok" for v in out.values()), "llm": brain}

    @app.get("/health")
    @app.get("/healthz")
    async def healthz():
        return {"service": "gateway", "status": "ok"}

    if enable_ui and STATIC.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")

        @app.get("/")
        def index():
            return FileResponse(STATIC / "index.html")
    return app


app = create_app() if os.environ.get("AUTOSTART", "1") == "1" else None
