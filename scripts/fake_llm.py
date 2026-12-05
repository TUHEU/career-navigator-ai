"""A tiny fake of the Anthropic Messages API, for testing the platform without an API key or internet.

Not an AI: it asks for one tool call based on keywords, then writes a sentence from the tool result.
Run:  python scripts/fake_llm.py 9100   then set ANTHROPIC_API_KEY=test ANTHROPIC_BASE_URL=http://127.0.0.1:9100
"""
import json
import sys

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

app = FastAPI()
CALLS = []


@app.get("/calls")
def calls():
    return CALLS


@app.post("/v1/messages")
async def messages(request: Request):
    body = await request.json()
    CALLS.append({"tools": [t["name"] for t in body.get("tools", [])], "system_has_rules": "Career Navigator" in body.get("system", ""),
                  "key": request.headers.get("x-api-key")})
    last = body["messages"][-1]
    if last["role"] == "user" and isinstance(last["content"], list):          # tool results came back
        res = json.loads(last["content"][0]["content"])
        if "error" in res:
            text = "Tool said: " + res["error"]
        elif "minutes" in res:
            text = f"About {round(res['minutes'])} minutes by road ({' > '.join(res['names'])})."
        elif "matches" in res:
            text = "Top match: " + res["matches"][0]["title"]
        else:
            text = "Done: " + json.dumps(res)[:80]
        return {"stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}
    q = str(last["content"]).lower()
    if "fail" in q:
        return JSONResponse({"error": "boom"}, status_code=529)
    if "nowhere" in q:
        use = {"name": "find_route", "input": {"from": "Atlantis", "to": "Mvan"}}
    elif "route" in q or "way from" in q:
        use = {"name": "find_route", "input": {"from": "Bastos", "to": "Mvan"}}
    elif "jobs" in q:
        use = {"name": "match_jobs", "input": {"have": ["Python", "Docker", "Git"], "years": 1}}
    else:
        return {"stop_reason": "end_turn", "content": [{"type": "text", "text": "Hello from the fake model."}]}
    return {"stop_reason": "tool_use", "content": [{"type": "tool_use", "id": "tu_1", **use}]}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 9100, log_level="warning")
