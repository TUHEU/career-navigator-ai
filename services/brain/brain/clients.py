"""HTTP access to the domain microservices (async, with timeouts)."""
from __future__ import annotations

import httpx


class ServiceError(Exception):
    """A domain service refused the input (4xx) — the message is safe to show the model/user."""


class Services:
    def __init__(self, urls, token="", client=None):
        self.urls = urls
        self.headers = {"x-internal-token": token} if token else {}
        self.client = client or httpx.AsyncClient(timeout=20.0)

    async def call(self, service, path, body=None, method="POST"):
        url = self.urls[service].rstrip("/") + path
        try:
            r = await self.client.request(method, url, json=body if method == "POST" else None,
                                          headers=self.headers)
        except httpx.HTTPError as e:
            raise RuntimeError(f"{service} service unreachable ({type(e).__name__})")
        if r.status_code == 400:
            try:
                msg = r.json().get("error", "bad request")
            except ValueError:
                msg = "bad request"
            raise ServiceError(msg)
        if r.status_code >= 400:
            raise RuntimeError(f"{service} service error {r.status_code}")
        return r.json()

    async def get(self, service, path):
        return await self.call(service, path, method="GET")

    async def status(self):
        out = {}
        for name, url in self.urls.items():
            try:
                r = await self.client.get(url.rstrip("/") + "/health", timeout=3.0)
                out[name] = "ok" if r.status_code == 200 else f"http {r.status_code}"
            except httpx.HTTPError:
                out[name] = "down"
        return out
