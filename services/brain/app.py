"""Brain service: LLM chat with tool calling over the domain microservices."""
import asyncio
import json
import os
from pathlib import Path

from brain.clients import Services
from brain.config import Settings
from brain.engine import Engine
from brain.hubproxy import build_hubproxy
from fastapi import Request
from fastapi.responses import JSONResponse, StreamingResponse
from svc.base import make_service

MODEL_DIR = Path(os.environ.get("MODEL_DIR", Path(__file__).parent / "models"))


def create_app(engine=None):
    cfg = Settings()
    app = make_service("brain")
    if engine is None:
        services = Services(cfg.services, cfg.internal_token)

        def offline_factory():
            from brain.offline_assistant import Assistant
            hub = build_hubproxy(cfg.services, cfg.internal_token)
            return Assistant.build(hub, MODEL_DIR, False)
        engine = Engine(cfg, services, offline_factory=offline_factory)
    app.state.engine = engine

    async def body_of(request):
        try:
            b = await request.json()
            return b if isinstance(b, dict) else {}
        except Exception:
            return {}

    @app.post("/chat")
    async def chat(request: Request):
        b = await body_of(request)
        try:
            return JSONResponse(await engine.chat(b.get("message"), b.get("session_id"), b.get("profile")))
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)

    @app.post("/chat/stream")
    async def chat_stream(request: Request):
        """Server-sent events: tool_call / tool_result progress, then one final 'message' event."""
        b = await body_of(request)
        q: asyncio.Queue = asyncio.Queue()

        async def run():
            try:
                res = await engine.chat(b.get("message"), b.get("session_id"), b.get("profile"), emit=q.put)
                await q.put({"event": "message", **res})
            except ValueError as e:
                await q.put({"event": "error", "error": str(e)})
            except Exception:
                await q.put({"event": "error", "error": "internal error"})
            await q.put(None)

        task = asyncio.create_task(run())

        async def gen():
            try:
                while (item := await q.get()) is not None:
                    yield f"event: {item['event']}\ndata: {json.dumps(item, ensure_ascii=False, default=str)}\n\n"
            finally:
                task.cancel()
        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/status")
    async def status():
        return {**await engine.status(), "services": await engine.sv.status()}

    @app.delete("/session/{sid}")
    async def delete_session(sid: str):
        engine.store.delete(sid)
        return {"deleted": True}

    @app.get("/models")
    async def models():
        return await engine.status()
    return app


app = create_app() if os.environ.get("AUTOSTART", "1") == "1" else None
