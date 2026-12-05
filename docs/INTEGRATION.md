# Integrating with Career Navigator

Everything goes through the gateway: `http://<host>:8080`. Send JSON, receive JSON. Errors are
`{"error": "..."}` with 400 (bad input), 401 (API key), 413 (too large), 429 (rate limit), 502 (a service is down).
When `API_KEYS` is set, add `X-API-Key: <key>` (or `Authorization: Bearer <key>`). **Call it from your backend, not from
the browser/app**, so the key stays secret; use `CORS_ORIGINS` only if a browser must call it directly.

## Endpoints (all `POST` unless noted)

| Path | Body | Returns (main fields) |
|---|---|---|
| `/api/chat` | `{message, session_id?, profile?}` | `{reply, session_id, model, degraded, tool_calls[]}` (offline mode adds `intent`, `data`) |
| `/api/chat/stream` | same | Server-sent events: `tool_call`, `tool_result`, then one `message` event |
| `DELETE /api/chat/{session_id}` | — | forget a conversation |
| `/api/career/cv/analyze` | `{text, years?, education?}` | `{skills[], years, education, languages[], experiences[], confidence{}, to_verify[], assumptions[], top_matches[], skills_to_add_next[]}` |
| `/api/career/cv/upload` | raw body: a CV file (PDF, Word, ODT, HTML, TXT; PNG/JPEG scans when OCR is installed), ≤ 5 MB | same as analyze, plus `reading{method, ocr_confidence, warnings}` |
| `/api/career/rank` | `{job, candidates[{id?, filename?, text \| file_b64, corrections?, validated?}], lang?, use_model?}` | recruiter ranking: `{ranking[], unscored[], counts, job, model, notice}` — see `docs/RECRUITER.md` |
| `/api/career/rank/report` | `{ranking: <answer of /rank>, format: "pdf" \| "csv"}` | the file (PDF A4 landscape or CSV) |
| `GET /api/career/rank/capabilities` | | which formats can be read here (OCR, antiword, pdftotext) |
| `GET /api/career/audit?limit=` | | access log of CV processing: who ranked / exported / read how many CVs (no CV content) |
| `/api/career/match` | `{have: [skill ids], years, education: secondary|bachelor|master}` | `{matches[{id,title,city,probability,fit,missing_required,missing_names,...}]}` |
| `/api/career/path` | `{have[], role}` | `{steps[], total_weeks, naive_weeks, ...}` |
| `/api/career/plan` | `{have[], weeks}` | `{skills[], used_weeks, qualified_after[], ...}` |
| `/api/trip/route` `/plan` `/departure` `/nearest` | see the UI / `services/trip/app.py` | routes with `names`, `minutes`, `km`, `path` |
| `/api/health/triage` | `{symptoms[], age, days, location?}` | `{level, level_label, advice, facility, disclaimer}` |
| `/api/queue/recommend` `/schedule` `/tune` | | |
| `GET /api/meta`, `/api/models`, `/api/status` | | catalogue (valid ids), model metrics, health of every service |

`profile` (chat) accepts only `name, skills, years, education, location, goal, language`; anything else is dropped.
Pass what Career Navigator already knows about the user so the assistant doesn't re-ask. Skills may be names
("Python") in chat, ids (`python`) in the career endpoints — `GET /api/meta` lists ids.

Real example (`/api/career/cv/analyze` with `{"text":"Bachelor in CS. 2 years of Python, FastAPI and Docker experience."}`):
```json
{"skills":[{"id":"docker","name":"Docker","mentions":1,"implied":false},{"id":"fastapi","name":"FastAPI","mentions":1,"implied":false},{"id":"linux","name":"Linux","mentions":0,"implied":true},{"id":"python","name":"Python","mentions":1,"implied":false},{"id":"rest_api","name":"REST APIs","mentions":0,"implied":true}],
 "years":2,"education":"bachelor","assumptions":[],
 "top_matches":[{"title":"AI / LLM Engineer","probability":0.553,"fit":"possible","missing_names":["LLM applications"]}],
 "skills_to_add_next":[{"id":"git","name":"Git","weeks":1},{"id":"ci_cd","name":"CI/CD","weeks":2}]}
```
`implied: true` skills were not written in the CV: they are prerequisites of skills that were (FastAPI needs REST APIs and
Python), so they count towards matching. Show them differently from the detected ones.
`assumptions` lists what the analyser guessed (e.g. "No degree keyword found: education assumed 'secondary'") — show it
to the user so they can correct it, then re-call with `years`/`education` set.

## Flask (Python backend)
```python
import requests
AI = "http://ai-gateway:8080"; HEAD = {"X-API-Key": "..."}

def ai_chat(user, message):
    r = requests.post(f"{AI}/api/chat", headers=HEAD, timeout=120, json={
        "message": message, "session_id": f"user-{user.id}",
        "profile": {"name": user.first_name, "skills": user.skills, "years": user.years, "education": user.education}})
    r.raise_for_status()
    return r.json()          # {"reply": ..., "model": ..., "tool_calls": [...]}
```

## NestJS / Next.js (TypeScript)
```ts
export async function aiChat(userId: string, message: string, profile?: object) {
  const res = await fetch(`${process.env.AI_URL}/api/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-API-Key': process.env.AI_KEY! },
    body: JSON.stringify({ message, session_id: `user-${userId}`, profile }),
  });
  if (!res.ok) throw new Error((await res.json()).error ?? res.statusText);
  return res.json() as Promise<{ reply: string; model: string; degraded: boolean }>;
}
// CV upload: await fetch(`${AI}/api/career/cv/upload`, { method:'POST', headers:{'X-API-Key':KEY,'Content-Type':'application/pdf'}, body: pdfBuffer })
```

## Flutter (Dart) — call YOUR backend, which calls the gateway
```dart
final r = await http.post(Uri.parse('$api/ai/chat'),
  headers: {'Authorization': 'Bearer $jwt', 'Content-Type': 'application/json'},
  body: jsonEncode({'message': text}));
final reply = jsonDecode(r.body)['reply'];
```
Do not embed the gateway API key in a mobile app: anyone can extract it.

## Streaming progress
`/api/chat/stream` returns `text/event-stream`. It shows which tools the model is using, then the full answer
(text is not streamed token-by-token). Use it to show "Looking up jobs…" while waiting.

## Conversation memory
Per `session_id` (letters, digits, `_ . : -`, ≤ 80 chars): last 20 messages, 24 h (`SESSION_TTL_S`), kept in Redis.
Use one id per user (or per user and topic). If Redis is unreachable the brain falls back to in-process memory (lost on restart, not shared between replicas).
