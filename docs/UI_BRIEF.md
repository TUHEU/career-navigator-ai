# Career Navigator AI: design brief for the web app

Purpose: a brief for designing the web UI in Figma. It describes what the app does, every screen, and every function the UI must expose.
The current UI (`services/gateway/static/`) is a functional demo; this brief is the basis for a better-looking replacement.

## Short description
Career Navigator AI is a web app that guides students and young professionals in Cameroon. It also helps recruiters. A chat assistant,
backed by small AI models, answers questions about careers, travel across Cameroon, health and queues.

Two audiences:
- **Candidates:** analyse a CV, get matched with jobs, see a learning plan.
- **Recruiters:** upload many CVs and get them ranked for one job, with clear explanations.

Tone: trustworthy, calm, clear. The app handles personal data (CVs) and health information, so it must feel safe and never pushy.
The recruiter always decides, and the UI should say so.

## Global layout
- Left sidebar (collapses to a top bar on mobile): Assistant, Trips, Career, Recruiter, Health, Queue, Models.
- Each page: title, one-line description, controls on the left, results on the right (stacked on mobile).
- Shared elements: a status chip (AI online / offline / limited), an API-key prompt on first use, an English/French switch,
  toasts for errors, and empty, loading and error states for every result area. Disclaimer banners where needed.

## Screens and functionality

### 1. Assistant (chat)
- Chat in English or French, with streaming replies and small "tool used" steps while it works ("Finding route...").
- Suggested example chips: "Fastest way from Douala to Yaoundé at 8am", "I know Python and Git", "Which jobs fit me?", "I have fever and cough".
- A context bar shows what the assistant remembers: skills, location, age group.
- A label shows which brain answered (Claude, local model, or offline mode) and whether it fell back.
- "New conversation" and "Forget this conversation" actions.
- Rich answers can show a route map, a skill path, a job list or a triage card.

### 2. Career (for candidates)
- **Skills picker:** about 70 selectable chips with search and groups; years of experience; education (Secondary, Bachelor, Master).
- **Learning path:** pick a target role (21 roles) to get an ordered list of skills with weeks each, cumulative time, and "weeks saved vs naive order".
- **Study plan:** enter weeks available to get the best skills to learn, jobs unlocked, and a score chart over iterations.
- **Job matches:** a list of jobs with a probability bar, a fit tag (Strong / Possible / Stretch), city, missing skills and what drives the score.
- **CV analysis:** paste text or upload a file (PDF, Word, ODT, HTML, TXT, or a scan). The result shows:
  - skills found, with "implied" skills shown differently;
  - years, education and languages;
  - jobs held, as a timeline;
  - a confidence level per field, with "to verify" flags;
  - the assumptions the AI made, which the user can edit and re-run;
  - top job matches and "skills to add next".

### 3. Recruiter
- **Job setup:** choose an existing posting or custom criteria: must-have skills (filter), nice-to-have skills (raise the score),
  minimum years, minimum education, required languages (French / English).
- **CV intake:** drag-and-drop multiple files (up to 50) or paste text; file list with remove buttons; a notice if scans/OCR are not available on the server.
- **Ranking table:** one row per candidate:
  - rank, name, e-mail and phone read from the CV;
  - match % bar and a level tag: Strong (green), Medium (amber), Weak (orange), Filtered out (red, but still visible);
  - criteria met (e.g. 5/7) and what is missing;
  - "to verify" flags.
- **Candidate detail panel:**
  - the reasons for the score, line by line;
  - what was read: skills, years, education, languages, jobs held, reading method and OCR confidence;
  - a correction editor (skills, years, education, languages) with "Recalculate" and "Validate", a "corrected / validated" badge,
    and "Reopen" to go back to the AI reading.
- **Unscored list:** files that could not be read or are not CVs, with the reason.
- **Exports:** Download PDF report, Download CSV.
- **Access log view:** who ranked or exported and how many CVs; no CV content.
- Fixed notice: "The recruiter always decides: nothing is rejected automatically. Sex, age, address and photo are never read.
  Name, e-mail and phone never count in the score."

### 4. Trips (all of Cameroon)
The trip planner covers the whole country, not one city: all ten regions, with major cities (Yaoundé, Douala, Bafoussam, Bamenda, Garoua,
Maroua, Ngaoundéré, Bertoua, Ebolowa, Buea, Limbé, Kribi...), the neighbourhoods and landmarks inside them, and the roads between cities.
- **Map:** a country map with regions, cities and main roads, zoomable down to a city view with neighbourhoods and facilities. Search-as-you-type
  for places, grouped by region and city.
- **Controls:** from, to, departure time slider, raining and weekend toggles, fastest/shortest mode.
- **Find route:** the route is drawn on the map with total minutes, km, the steps (cities and roads passed), and an "algorithm efficiency" note.
  Long inter-city routes show a stage list (e.g. Douala > Edéa > Yaoundé) with time per leg.
- **Best time to leave:** a traffic curve over the day with the best and worst times marked.
- **Multi-stop planner:** pick several stops, possibly in different cities, and the AI suggests the best order, with time saved vs your order
  and an optional return trip.
- **Nearest hospital or clinic** from any place in the country, with travel time (also used by Health).
- Design note: the screen must work at both scales (country overview and city detail), and must make clear when a place has no road data yet.

### 5. Health (educational triage)
- A permanent disclaimer: not medical advice.
- Symptom chips, with a separate red-flag group (chest pain, breathing trouble, confusion, heavy bleeding, stiff neck); age group, days ill, location
  (anywhere in Cameroon).
- **Result card:** urgency level (Self-care / See a clinic today / Emergency, colour-coded), advice, and the nearest suitable facility with travel time.
- "Which questions matter most?" shows an importance chart.
- Selecting a red flag should instantly show an emergency state.

### 6. Queue (service desk)
- A campus grid map with 4 counters, an entrance and walls, with a selectable start cell.
- Service picker (registration, payments, transcripts, advising), priority, and current queue lengths per counter.
- **Best counter:** the walking path is drawn, with walk time, wait time and people ahead.
- **Optimise waiting tickets:** a before/after chart of weighted waiting time and % improvement.
- **Tune dispatch rule:** shows the tuned weights.

### 7. Models (transparency)
- One card per AI model (traffic, job match, health, queue, chat intents, recruiter ranking) showing task, architecture and key metrics
  (error, accuracy, AUC).
- A badge "trained on synthetic data" or "trained on your data", and a note on what the numbers do and do not prove.

## States and components to design
- Chips (toggle), tags (Strong / Medium / Weak / Filtered, Possible / Stretch), progress bars, score badges.
- Data table with expandable rows, timeline, bar and line charts, maps (country, city and campus grid).
- File dropzone with a per-file status (reading, scanned, unreadable).
- Banners: disclaimer, privacy notice, offline mode.
- Modals: API key, confirm "forget conversation".
- Empty, loading, error, offline and rate-limited states.
- Light mode first, dark mode optional. Accessible contrast and keyboard focus. Level tags use icons plus labels, not colour alone.

## Key flows to prototype
1. **Candidate:** upload CV, see the read skills and the fields to verify, fix assumptions, see job matches, then the learning path.
2. **Recruiter:** define the job, drop 20 CVs, see the ranked list, open a candidate, correct a skill, recalculate, download the PDF.
3. **Trip:** pick Douala and Bafoussam, see the route on the country map with stage list, then zoom into the destination city.
4. **Health:** select symptoms, see the result, then the nearest facility on the map.

## Notes for the developer (not for the Figma file)
- The shipped trip data (`services/trip/data/yaounde.json`) is a sample road graph of Yaoundé only. A nationwide Trips screen needs a
  Cameroon-wide road graph (cities, inter-city roads, regions) added to the data and the trip service; until then the UI should treat places
  outside Yaoundé as unavailable.
- Backend endpoints for each screen are listed in `docs/INTEGRATION.md` and `docs/RECRUITER.md`.

## Update

Trips now covers the whole country: search any town or place, real map with Map / 3D / Satellite, a place guide, night-driving warnings. See the README section Trips across Cameroon.
