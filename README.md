# Career Navigator AI — microservices

The AI Hub rebuilt as Docker microservices that plug into the Career Navigator platform.
One public URL (the gateway) for your apps; everything else is private.

```
 Career Navigator app / backend / web ──►  gateway :8080  (API key, rate limit, CORS, web UI)
                                              │
                      ┌───────────────────────┼────────────────────────────┐
                      ▼                       ▼                            ▼
                    brain  ── tools ──►  career   trip   health   queue   (private network)
        (language model + memory)        CV, jobs  A*,GA   triage   tickets
          │         │                    skill     PSO
   Claude API   Ollama (local)           paths
   or offline rules ◄─ automatic fallback        redis = conversation memory
```

| Service | What it does |
|---|---|
| **gateway** | The only published port. API-key auth, per-client rate limit, CORS allow-list, request-size cap, the demo web UI, `/api/*` routing. |
| **brain** | The chat assistant. A **language model** (Claude API, or a local Ollama model) decides which **tools** to call; the tools are the other services. Keeps conversation memory (Redis). If no model is reachable it falls back to the original offline rule-based assistant, so chat never goes dark. |
| **career** | 70-skill / 21-role / 52-posting taxonomy (EN/FR aliases), A* learning paths, GA study plans, neural-network job matching, **CV analysis** (paste text or upload PDF, Word, ODT, HTML, TXT or a scan; years from dated jobs, languages, education, per-field confidence, prerequisite skills flagged `implied`) and a **recruiter mode**: rank many CVs for one job with an explained score and Strong/Medium/Weak/Filtered-out levels, recruiter corrections, PDF/CSV report, access log (see `docs/RECRUITER.md`). |
| **trip** | Journeys across all of Cameroon: A* on a national road graph (49 towns, real OpenStreetMap road length and shape), a traffic network and A* inside Yaoundé, GA stop ordering, a departure-time scan that avoids night driving, a searchable guide of ~840 places. |
| **health** | Educational symptom triage with hard-coded red-flag rules. Not medical advice. |
| **queue** | Service-desk counter recommendation, GA ticket scheduling. |

## Start it

```bash
cp .env.example .env          # set INTERNAL_TOKEN (openssl rand -hex 24); optionally API_KEYS and ANTHROPIC_API_KEY
docker compose up --build     # first build trains the small models (~1 min); open http://localhost:8080
```

Local open model instead of (or as a fallback to) Claude — runs on your machine, needs ~6 GB RAM and a first-time download:

```bash
docker compose --profile local-llm up --build        # then set LLM_PROVIDER=ollama in .env (or leave auto)
```

No Docker? `pip install -r services/<each>/requirements.txt` then `./scripts/run_local.sh` starts all six as processes.

## How "smart" is it — the honest version

* **The language ability comes from the model you plug in.** With `ANTHROPIC_API_KEY` set, chat is answered by Claude
  (default model `claude-sonnet-5-5`, change with `ANTHROPIC_MODEL`), which calls the tools for facts. A model like
  Claude cannot be trained from scratch on a laptop or in this project; this design gives you its quality while
  your own services supply the career data, routes and plans. With a local Ollama model it works offline but is
  noticeably weaker. With neither, it uses the original offline assistant (fixed intents, English/French).
* **The neural networks here are small** (NumPy MLPs). They are trained on **synthetic, rule-generated data**, so their
  accuracy figures (`/api/models`) measure how well they learned those rules, **not** real hiring or traffic outcomes.
  Real data is plugged in with `scripts/ingest_esco.py` and `scripts/ingest_postings_csv.py` — see `docs/DATASETS.md`.
* Job postings, traffic, hospitals and queue times shipped here are **sample data**.

## Training and measuring the models
```bash
python scripts/train_report.py     # trains every network from scratch, prints held-out metrics (--keep saves them)
python scripts/eval_intents.py     # scores the offline chat's intent model on unseen phrasings (dev | fresh | blind)
python scripts/eval_ranker.py      # recruiter side: how well CVs are read and ranked (keywords vs explained score vs model)
python scripts/train_ranker.py --data annotated.json   # learn the ranking from your own hired/refused decisions
python scripts/scan_folder.py cvs/ --must Python --min-years 2   # rank a folder of CVs without the web service
```
All networks train with Adam, a cosine learning-rate decay and (where there is a validation split) early stopping that
keeps the best epoch. Typical numbers on the shipped synthetic data, so they measure fit to the rules, not real outcomes:

| Model | Metric (held out) |
|---|---|
| traffic multiplier (trip) | MAE ≈ 0.006 vs the noise-free rule |
| job match (career) | MAE ≈ 0.012 vs the true probability |
| service time (queue) | MAE ≈ 0.4 min vs noise-free truth (2.1 min against raw noisy samples, 4.0 for a mean-only baseline) |
| triage urgency (health) | accuracy ≈ 91 %, under-triage 1.4 % after PSO threshold tuning |
| offline chat intents (brain) | ≈ 95–98 % on ~210 unseen EN/FR phrasings incl. 24 out-of-domain ones (the dev/fresh/blind sets were all used for development, so expect a few points less on new phrasings; misses fall back to "I didn't get that") |
| recruiter ranking (career) | AUC ≈ 0.93 for the trained model, 0.91 for the explained score, 0.73 for plain keywords — on **generated** CVs and a simulated recruiter, so a self-check only; run `eval_ranker.py` on your own annotated CVs |

The offline intent model has an explicit *out-of-domain* class, repairs typos (`heyyy`, `hopsital`), and a red-flag
symptom (chest pain, can't breathe…) is always routed to triage whatever the classifier said.

## Documentation
* `docs/INTEGRATION.md` — API reference and drop-in clients for Flask, NestJS/Next.js and Flutter.
* `docs/RECRUITER.md` — ranking many CVs for one job: rules, file formats, request/response, retraining on your own decisions.
* `docs/DATASETS.md` — getting real data (ESCO, postings CSV) and retraining.

## Test it
```bash
./scripts/test_all.sh         # 4 domain services + brain + gateway + ingest scripts + repo invariants
```
Tests need no network or API key: the language model and the domain services are mocked where they are not the
thing under test. `scripts/fake_llm.py` is a stand-in for the Anthropic API if you want to try the whole stack
without a key.

## Security notes
* Set `INTERNAL_TOKEN`; internal services answer 403 without it. Compose runs them on a private network with no
  internet, read-only filesystems, dropped capabilities and a non-root user.
* Set `API_KEYS` before exposing the gateway. Empty means open — fine on localhost only. Terminate TLS in front
  (nginx/Caddy/your cloud load balancer); the gateway speaks plain HTTP.
* CV text and the chat go to Claude's API when a key is configured (and only then). Use `LLM_PROVIDER=ollama` or
  `offline` if CVs must not leave your servers; tell users how their data is handled.
* Rate limiting is in-memory per gateway process; run one gateway replica or put a limiter at the edge.
* The recruiter mode handles personal data (CVs). The ranking itself runs on your servers and never sends a CV to Claude; the career
  service has no database and keeps no CV after the request (the web UI keeps them only in the browser tab). Anyone with an API key can rank
  CVs and read the access log, so give recruiter keys only to recruiters, keep `API_KEYS` set, and tell candidates how their CVs are used.
  Name, e-mail, phone and the full text of the CVs travel through the gateway: terminate TLS in front of it. The ranking is a decision aid, not a decision.
* The web UI (served by the gateway at `/`, built from the Figma design: Assistant, Career, Recruiter, Trips, Health, Queue, Models) asks for
  the API key in a browser prompt and stores it in localStorage. The EN/FR toggle currently only sets the report language; the interface text
  is English. The Trips map is a real map (MapLibre, vendored in `static/vendor`): OpenStreetMap, 3D buildings (OpenFreeMap) and Esri satellite imagery, loaded from those providers at runtime. It's fine for a demo; don't ship
  it as your production front end (set `ENABLE_UI=0`).

## What was not verified here
`docker compose up -d --build` completed and all services reported healthy. The trip database volume was writable, and itinerary notes survived a trip-container restart. All 15 browser end-to-end tests and the complete test runner passed against the Docker stack. This run used the offline assistant; real Claude and Ollama calls were not exercised. The request/response shapes follow the public API formats and are tested against mocks.
The recruiter mode was exercised with generated CVs and text, DOCX, ODT and HTML files, a blank PDF and in a real browser (rank, details, correction),
OCR was run once in the Docker image on a generated PNG (95 % confidence, skills read correctly), but **`.doc` files were never read** and no real CV was used.
Check the OCR and `.doc` paths with a few real files (`scripts/scan_folder.py`).

## Trips across Cameroon

* `services/trip/data/cameroon.json`: 49 towns and 71 roads between them. Road length and shape are © OpenStreetMap contributors (ODbL), fetched through the public OSRM demo server by `scripts/build_cameroon_roads.py` (run once, needs internet; the service never calls out). A few roads OSM cannot route (for example Bertoua–Batouri, Ntui–Yoko–Tibati, Mbanga–Kumba) are straight-line estimates ×1.3 and are flagged as estimates.
* `services/trip/data/places.json`: Yaoundé = the curated list in `yaounde_places.json` (156 places; contributor names and ids removed). Other towns = names and positions from OpenStreetMap/Nominatim via `scripts/build_cameroon_places.py` (name, category and position only; nothing is invented).
* Intercity time uses the OSRM duration capped between 30 and 55 km/h (OSRM is optimistic for Cameroonian national roads), +15 % in rain. **These speeds are assumptions, not measured travel times.** Inside Yaoundé the traffic network from before applies; in other towns local legs are straight-line estimates ×1.3, because no street graph is loaded there. The UI and API say so (`estimated`, `notes`).
* Trips longer than a day report arrival on the next day and the hours that fall between 18:30 and 05:30; "best time to leave" prefers departures without night driving.
* New endpoints: `/api/trip/journey`, `/journey/plan`, `/journey/departure`, `/journey/nearest`, `/places/search`, `/places/get`, `GET /api/trip/network`. The older Yaoundé-only `/route`, `/plan`, `/departure`, `/nearest` still work. `services/health` keeps its own copy of `domains/trip.py` and `data/yaounde.json`, unchanged.
* Docker: the Compose images built successfully and all services reported healthy. The `trip-data` volume was writable, and an itinerary's notes survived a trip-container restart. Not verified: the map on real GPUs (tested in headless Edge with a software renderer; terrain relief is opt-in because it is slow there), and the accuracy of the OSM place data (some names have typos, some places are missing).

## Itineraries and recommendations

The Trips map borrows the capstone's useful map interactions: filterable, clickable place markers, numbered itinerary stops, and opt-in current-location tracking. It uses this project's MapLibre/OpenStreetMap map, Cameroon road graph, 3D buildings and satellite layers; it does not copy the capstone's placeholder Mapbox-token widget. Place pins can be filtered by town and category. Current location is requested only after the user presses Track my location, remains in the browser, and is cleared when tracking stops or the user leaves Trips.

The Trips page also lets people save named itineraries with dates, ordered stops, day numbers and a note for each stop. The app calculates the driving route, can optimize stop order within each day, show the route on the map, copy the itinerary as text, and create a read-only share link. Place suggestions explain how they match selected interests and can learn from categories in a user's saved itineraries.

Itineraries are stored in SQLite in the trip service's `trip-data` Docker volume (`/data/trips.db`). The browser keeps a random anonymous profile ID; it is not an account or authentication. Anyone with that ID can read and change the associated itineraries, so treat it like a password. Share links are separate, revocable, and read-only. When API keys are enabled, a shared-link viewer also needs a valid key to use the app.

The browser suite is separate from the default test runner because it requires a running stack and Chromium/Edge:

```
docker compose up -d --build
python -m pytest -p no:cacheprovider tests/test_e2e_browser.py -v
```

The suite makes many API calls from one browser client. On Windows PowerShell, set `$env:RATE_LIMIT_PER_MIN = "1000"` before starting a **test-only** stack so the normal per-client limit does not interrupt the run. It exercises page navigation and workflows including saved itineraries, notes and days, adding a place, recommendations, sharing and revoking a link. Set `STACK_URL` and `STACK_API_KEY` when using a non-default stack.

## Testing

```
python scripts/run_all_tests.py          # every suite, one summary (about 1 minute)
python scripts/run_all_tests.py trip     # only some suites: trip career health queue brain gateway repo
```

| Where | What it covers |
|---|---|
| `services/trip/tests` | Yaoundé routing and traffic; the national layer: road distances, every town reachable, rain, night driving, arrival day, multi-stop optimum, place search and details, validation |
| `services/career/tests` | CV reading, skills/roles, learning paths, job matching, recruiter ranking, blind scoring, corrections, reports, audit log |
| `services/health/tests`, `services/queue/tests` | red-flag safety rule, triage levels, counter recommendation, scheduling, input validation |
| `services/brain/tests` | LLM tool loop and fallback, sessions, offline intent model (held-out phrasings), hub proxy to the whole-country trip endpoints |
| `services/gateway/tests` | routing and internal token, API keys, rate limit, size caps, CORS, 502 on a dead service, national trip routes, static files |
| `tests/` | repo-wide rules (shared code copies stay identical, taxonomy aliases), the Cameroon data files (connected graph, plausible roads, unique places, no private fields), the web UI statically (JS parses, every element id and `/api` path the scripts use exists, files are served), and `test_stack_smoke.py` |

`tests/test_stack_smoke.py` talks to a **running** stack (`docker compose up -d`, default `http://127.0.0.1:8080`, override with `STACK_URL` and `STACK_API_KEY`); it is skipped when nothing answers.

The browser suite covers key user flows, including itinerary management. Map rendering and 3D/satellite interactions have been checked in headless Edge, but are not covered by automated browser assertions. There is no CI workflow yet.

## Sharing on your network

The gateway publishes port 8080 on all of the host's addresses, so people on the same network can open `http://<host-ip>:8080`.

1. Set `API_KEYS=` in `.env` (a long random value) and run `docker compose up -d gateway`. Without a key the whole API, including CV ranking, is open to anyone who can reach the port. The page itself loads without a key and asks for it; give the key only to people you trust.
2. Windows blocks incoming connections by default. In an **administrator** PowerShell: `New-NetFirewallRule -DisplayName "Career Navigator AI (8080)" -Direction Inbound -Protocol TCP -LocalPort 8080 -Action Allow -Profile Domain,Private`.
3. Find the host address with `ipconfig` (IPv4 address) and share `http://<that address>:8080`.

Notes: the viewer's browser also needs internet access for the map tiles (OpenStreetMap, OpenFreeMap, Esri). Company networks sometimes isolate devices from each other, which no setting here can change. Plain HTTP is fine inside a trusted network; for anything reachable from the internet put the gateway behind HTTPS (a reverse proxy or a tunnel). When the gateway has `API_KEYS`, run the smoke tests with `STACK_API_KEY=<key>`.

## Your own AI (no API keys)

The chat can run on an open-weights model that **you** host, so no message ever goes to Anthropic, OpenAI or anyone else.

```
# .env
LLM_PROVIDER=ollama                  # only ever use your own model (an ANTHROPIC_API_KEY is ignored in this mode)
OLLAMA_MODEL=qwen2.5:3b-instruct     # about 2 GB; qwen2.5:7b-instruct (about 4.7 GB) is better but needs more RAM and is slower

docker compose --profile local-llm up -d      # downloads the Ollama image (about 5 GB) and the model once, then runs offline
```

* If the model server is down or answers nothing, the chat falls back to the built-in offline model (`LLM_PROVIDER=offline` uses only that). Tests: `services/brain/tests/test_brain.py`.
* Measured on an i5-12400 without a GPU, 3B model: 15-60 s per answer (longer when it calls tools), about 4 GB of RAM. A GPU makes it many times faster.
* **Quality limits of a 3B model:** it follows the tools but sometimes misreads their numbers or invents details (it once called a road trip a "bus" and halved a travel time). The tools' own results are correct; check numbers against the result cards, or use a larger model.
* This is *using* an open model, not training one: training a ChatGPT/Claude-class model from scratch needs thousands of GPUs. What you can do yourself is fine-tune an open model on your own data (LoRA, needs a GPU) or train small task models like the ones in this project (`scripts/train_report.py`).
* After the model is downloaded you can remove the `egress` network from the `ollama` service in `docker-compose.yml` so that the model server has no internet access at all.