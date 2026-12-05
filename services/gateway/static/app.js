"use strict";

/* ------------------------------------------------------------------ helpers */
const NS = "http://www.w3.org/2000/svg";
let META = null;
let CHAT_CTX = {};
let SESSION_ID = null;
const QUEUE = { cell: [0, 0], best: null, path: null };

function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) e.setAttribute(k, v === true ? "" : v);
  }
  append(e, kids);
  return e;
}
function s(tag, attrs, ...kids) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v != null) e.setAttribute(k, v);
  }
  append(e, kids);
  return e;
}
function append(e, kids) {
  for (const c of kids.flat(Infinity)) {
    if (c == null || c === false) continue;
    e.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
}
const $ = (sel) => document.querySelector(sel);
const fmtHour = (x) => {
  const m = Math.round((((x % 24) + 24) % 24) * 60);
  return String(Math.floor(m / 60) % 24).padStart(2, "0") + ":" + String(m % 60).padStart(2, "0");
};
const num = (x, d = 1) => Number(x).toFixed(d).replace(/\.0+$/, "");
const placeName = (id) => (META.places.find((p) => p.id === id) || {}).name || id;
const skillName = (id) => (META.career.skills.find((k) => k.id === id) || {}).name || id;
const cap = (t) => t.charAt(0).toUpperCase() + t.slice(1);

const store = {
  get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private mode */ } },
  del(k) { try { localStorage.removeItem(k); } catch (e) { /* private mode */ } },
};

function authHeaders() {
  const key = store.get("cn_api_key");
  return key ? { "X-API-Key": key } : {};
}
async function parse(res) {
  let json = {};
  try { json = await res.json(); } catch (e) { json = { error: "The server sent an unreadable answer." }; }
  return json;
}

/* ------------------------------------------------- connection states (design: "Clear guidance in every state") */
class ApiError extends Error {
  constructor(message, status, retryAfter) { super(message); this.status = status; this.retryAfter = retryAfter; }
}
const CONN = { state: "ok", dismissed: false };
function setConn(state) {
  if (CONN.state === state) return;
  CONN.state = state;
  const bar = $("#conn-banner");
  if (!bar) return;
  if (state === "ok" || (state === "nokey" && CONN.dismissed)) { bar.hidden = true; bar.replaceChildren(); return; }
  bar.hidden = false;
  bar.className = "conn " + state;
  if (state === "lost") {
    bar.replaceChildren(h("span", { class: "ico" }, "!"),
      h("div", null, h("b", null, "Connection lost. Your work stays visible."), h("small", null, "Connected actions are paused. Try reconnecting.")),
      h("button", { type: "button", class: "ghost", onclick: () => initStatus() }, "Retry connection ↗"));
  } else {
    bar.replaceChildren(h("span", { class: "ico" }, "!"),
      h("div", null, h("b", null, "Enter an API key to use connected services."), h("small", null, "You can explore the interface without one.")),
      h("button", { type: "button", class: "primary", onclick: () => settingsDialog() }, "Enter API key"),
      h("button", { type: "button", class: "ghost", onclick: () => { CONN.dismissed = true; setConn("ok"); } }, "Explore without a key"));
  }
}
async function send(path, init) {
  let res;
  try { res = await fetch(path, init); }
  catch (e) { setConn("lost"); throw new ApiError("Connection lost. Your work stays visible.", 0); }
  if (CONN.state === "lost" || (CONN.state === "nokey" && res.ok)) setConn("ok");
  return res;
}
function httpError(res, json) {
  if (res.status === 401) { setConn("nokey"); return new ApiError("Connected actions are paused. Enter an API key to continue.", 401); }
  if (res.status === 429) return new ApiError("The request limit was reached. Try again shortly. Your inputs are still here.", 429, Number(res.headers.get("Retry-After")) || 60);
  return new ApiError(json.error || res.statusText, res.status);
}
async function api(path, body) {
  const res = await send(path, {
    method: body === undefined ? "GET" : "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const json = await parse(res);
  if (!res.ok) throw httpError(res, json);
  return json;
}
async function apiFile(path, file) {
  const res = await send(path, { method: "POST", headers: { "Content-Type": file.type || "application/octet-stream", ...authHeaders() }, body: file });
  const json = await parse(res);
  if (!res.ok) throw httpError(res, json);
  return json;
}

/* A recoverable error: say what happened, that nothing is lost, and offer the next step. */
function notice(kind, badge, title, text, ...actions) {
  return h("div", { class: "notice-card " + kind, role: kind === "red" ? "alert" : "status" },
    badge ? h("span", { class: "badge" }, badge) : null, h("b", null, title), text ? h("p", null, text) : null,
    actions.length ? h("div", { class: "btns" }, actions) : null);
}
function errorCard(err, retry) {
  const status = err.status;
  const rate = status === 429, lost = status === 0, nokey = status === 401;
  const title = err.title || (rate ? "A short pause before the next request." : lost ? "Connection lost. Your work stays visible." : nokey ? "Connected actions are paused." : "Let's try a different way.");
  let action = null;
  if (nokey) action = h("button", { type: "button", class: "primary", onclick: () => settingsDialog() }, "Enter API key");
  else if (retry) {
    action = h("button", { type: "button", class: "ghost" }, lost ? "Retry connection ↗" : "Try again");
    action.addEventListener("click", () => retry());
    if (rate) {
      let t = Math.min(err.retryAfter || 60, 60);
      action.disabled = true;
      const tick = () => {
        if (!action.isConnected) return;
        if (t <= 0) { action.disabled = false; action.textContent = "Try again"; return; }
        action.textContent = `Try again in ${t--}s`;
        setTimeout(tick, 1000);
      };
      tick();
    }
  }
  return notice(rate ? "amber" : "red", err.badge || "", title, err.message, action);
}

/* Run an async action while the buttons of a form are disabled; show recoverable errors in `box`. */
async function run(scope, box, fn) {
  const buttons = scope.querySelectorAll("button");
  buttons.forEach((b) => (b.disabled = true));
  box.setAttribute("aria-busy", "true");
  try {
    await fn();
  } catch (err) {
    const e = err instanceof ApiError ? err : new ApiError(err.message, -1);
    box.replaceChildren(h("div", { class: "card" }, errorCard(e, () => run(scope, box, fn))));
  } finally {
    buttons.forEach((b) => (b.disabled = false));
    box.removeAttribute("aria-busy");
  }
}
const card = (...kids) => h("div", { class: "card result" }, ...kids);

function chipGroup(container, items, initial = [], onChange) {
  const selected = new Set(initial);
  container.replaceChildren();
  for (const it of items) {
    const b = h("button", { type: "button", class: "chip", "aria-pressed": String(selected.has(it.id)) }, it.label);
    b.addEventListener("click", () => {
      if (selected.has(it.id)) selected.delete(it.id); else selected.add(it.id);
      b.setAttribute("aria-pressed", String(selected.has(it.id)));
      if (onChange) onChange([...selected]);
    });
    container.append(b);
  }
  return () => [...selected];
}

function fill(select, options, value) {
  select.replaceChildren();
  for (const o of options) {
    if (o.group) {
      const g = h("optgroup", { label: o.group });
      o.items.forEach((i) => g.append(h("option", { value: i.id }, i.name)));
      select.append(g);
    } else select.append(h("option", { value: o.id }, o.name));
  }
  if (value !== undefined) select.value = value;
}

function dropzone(label, input, onFiles) {
  input.addEventListener("change", () => { if (input.files.length) onFiles([...input.files]); input.value = ""; });
  ["dragenter", "dragover"].forEach((ev) => label.addEventListener(ev, (e) => { e.preventDefault(); label.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => label.addEventListener(ev, (e) => { e.preventDefault(); label.classList.remove("over"); }));
  label.addEventListener("drop", (e) => { if (e.dataTransfer && e.dataTransfer.files.length) onFiles([...e.dataTransfer.files]); });
}

function facts(pairs) {
  return h("dl", { class: "facts" }, pairs.map(([k, v]) => h("div", null, h("dt", null, k), h("dd", null, v))));
}
function hood(kind, label, text) {
  return h("div", { class: "hood " + kind }, h("b", null, label + ": "), text);
}
function sparkline(values, color = "#2463a2", label = "") {
  const W = 320, H = 70, p = 8;
  if (!values || values.length < 2) return h("span");
  const lo = Math.min(...values), hi = Math.max(...values);
  const span = hi - lo || 1;
  const pts = values.map((v, i) => `${p + (i * (W - 2 * p)) / (values.length - 1)},${H - p - ((v - lo) / span) * (H - 2 * p)}`);
  return h("div", null,
    s("svg", { class: "chart", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": label },
      s("polyline", { points: pts.join(" "), fill: "none", stroke: color, "stroke-width": 2.5, "stroke-linejoin": "round" })),
    label ? h("span", { class: "small" }, label) : null);
}
let DLG_CLOSE = null;
function dialog(...nodes) {
  const all = nodes.flat().filter((n) => n != null && n !== false);
  const isActions = (n) => n.nodeType === 1 && n.classList.contains("btns");
  const foot = $("#dlg-foot");
  DLG_CLOSE = DLG_CLOSE || $("#dlg-close");
  foot.replaceChildren(...all.filter(isActions).flatMap((n) => [...n.children]), DLG_CLOSE);
  $("#dlg-body").replaceChildren(...all.filter((n) => !isActions(n)));
  $("#dlg").showModal();
}

/* --------------------------------------------------------------------- map */
function mapEl(pathIds, opts = {}) {
  const P = META.places;
  const lat0 = Math.max(...P.map((p) => p.lat)), lon0 = Math.min(...P.map((p) => p.lon));
  const kx = 111.32 * Math.cos((lat0 * Math.PI) / 180), ky = 110.57;
  const pos = {};
  P.forEach((p) => (pos[p.id] = [(p.lon - lon0) * kx, (lat0 - p.lat) * ky]));
  const xs = Object.values(pos).map((v) => v[0]), ys = Object.values(pos).map((v) => v[1]);
  const pad = 1.6, W = Math.max(...xs) + 2 * pad, Hh = Math.max(...ys) + 2 * pad;
  const sc = 520 / W;
  const X = (id) => (pos[id][0] + pad) * sc, Y = (id) => (pos[id][1] + pad) * sc;
  const onPath = new Set([...(pathIds || []), ...(opts.stops || [])]);
  const svg = s("svg", { class: "map", viewBox: `0 0 520 ${Math.round(Hh * sc)}`, role: "img",
    "aria-label": "Map of the Yaoundé road sample with the route highlighted" });
  META.edges.forEach(([a, b]) => svg.append(s("line", { class: "edge", x1: X(a), y1: Y(a), x2: X(b), y2: Y(b) })));
  let route = null;
  if (pathIds && pathIds.length > 1) {
    route = s("polyline", { class: "route", points: pathIds.map((i) => `${X(i)},${Y(i)}`).join(" ") });
    svg.append(route);
  }
  P.forEach((p) => {
    if (p.type === "landmark") svg.append(s("circle", { class: "node", cx: X(p.id), cy: Y(p.id), r: onPath.has(p.id) ? 5 : 3.5 }));
    else svg.append(s("rect", { class: "fac" + (p.type === "hospital" ? " hosp" : ""), x: X(p.id) - 4, y: Y(p.id) - 4, width: 8, height: 8, rx: 2 }));
    if (p.type === "landmark" || onPath.has(p.id)) {
      svg.append(s("text", { class: onPath.has(p.id) ? "on" : "", x: X(p.id) + 7, y: Y(p.id) + 3 }, p.name.replace(" (sample)", "")));
    }
  });
  (opts.stops || []).forEach((id, i) => {
    svg.append(s("circle", { class: "stop", cx: X(id), cy: Y(id), r: 8 }));
    svg.append(s("text", { class: "stopnum", x: X(id), y: Y(id) + 3.5 }, String(i)));
  });
  if (route) requestAnimationFrame(() => {
    try { route.style.setProperty("--len", route.getTotalLength()); route.classList.add("draw"); } catch (e) { /* ignore */ }
  });
  return svg;
}

/* Cameroon overview: a generalised outline and the regional capitals (+ Kribi, Limbé). */
const CITIES = [
  { id: "douala", name: "Douala", region: "Littoral", lat: 4.05, lon: 9.70, dx: 8, dy: 12 },
  { id: "bafoussam", name: "Bafoussam", region: "West", lat: 5.47, lon: 10.42 },
  { id: "bamenda", name: "Bamenda", region: "North-West", lat: 5.96, lon: 10.15, dy: -6 },
  { id: "buea", name: "Buea", region: "South-West", lat: 4.15, lon: 9.24, dx: -8, dy: -4, end: true },
  { id: "limbe", name: "Limbé", region: "South-West", lat: 4.02, lon: 9.20, dx: -8, dy: 10, end: true },
  { id: "ebolowa", name: "Ebolowa", region: "South", lat: 2.90, lon: 11.15 },
  { id: "kribi", name: "Kribi", region: "South", lat: 2.94, lon: 9.91 },
  { id: "bertoua", name: "Bertoua", region: "East", lat: 4.58, lon: 13.68 },
  { id: "ngaoundere", name: "Ngaoundéré", region: "Adamawa", lat: 7.32, lon: 13.58 },
  { id: "garoua", name: "Garoua", region: "North", lat: 9.30, lon: 13.40 },
  { id: "maroua", name: "Maroua", region: "Far North", lat: 10.59, lon: 14.32 },
];
const YAOUNDE = { id: "yaounde", name: "Yaoundé", region: "Centre", lat: 3.87, lon: 11.52 };
const OUTLINE = [[9.0, 4.0], [9.5, 3.3], [9.8, 2.3], [11.3, 2.2], [13.0, 2.2], [16.1, 2.2], [16.2, 3.0], [15.2, 3.8], [15.0, 5.0],
  [14.5, 5.8], [14.6, 7.0], [15.4, 7.8], [14.2, 9.3], [14.1, 10.0], [15.0, 10.1], [15.5, 9.9], [14.9, 11.5], [14.2, 12.4], [14.5, 12.9],
  [14.0, 13.1], [13.2, 12.5], [13.7, 11.2], [13.2, 10.2], [12.8, 8.0], [12.2, 7.3], [11.8, 6.8], [11.0, 6.3], [10.4, 6.9], [9.8, 6.1],
  [9.0, 6.0], [8.7, 5.3], [8.5, 4.6]];
const covered = (id) => META.places.some((p) => p.id === id);
const cityOf = (id) => (covered(id) ? YAOUNDE : CITIES.find((c) => "city:" + c.id === id));
const tripName = (id) => (covered(id) ? placeName(id) : (cityOf(id) || {}).name || id);

function countryMap(fromId, toId) {
  const X = (lon) => (lon - 8.2) * 46, Y = (lat) => (13.4 - lat) * 44;
  const svg = s("svg", { class: "country-map", viewBox: "0 0 380 530", role: "img", "aria-label": "Generalised map of Cameroon with cities and road coverage" });
  svg.append(s("polygon", { class: "land", points: OUTLINE.map(([lo, la]) => `${X(lo)},${Y(la)}`).join(" ") }));
  const a = cityOf(fromId), b = cityOf(toId);
  if (a && b && a !== b) svg.append(s("line", { class: "leg", x1: X(a.lon), y1: Y(a.lat), x2: X(b.lon), y2: Y(b.lat) }));
  [YAOUNDE, ...CITIES].forEach((c) => {
    const cov = c === YAOUNDE;
    if (cov) svg.append(s("circle", { class: "halo", cx: X(c.lon), cy: Y(c.lat), r: 11 }));
    svg.append(s("circle", { class: "city" + (cov ? " covered" : ""), cx: X(c.lon), cy: Y(c.lat), r: cov ? 4.5 : 3.5 }));
    if (c === a || c === b) svg.append(s("circle", { class: "ring", cx: X(c.lon), cy: Y(c.lat), r: 9 }));
    svg.append(s("text", { class: cov ? "covered" : "", x: X(c.lon) + (c.dx == null ? 8 : c.dx), y: Y(c.lat) + (c.dy == null ? 3 : c.dy), "text-anchor": c.end ? "end" : "start" }, c.name));
  });
  return svg;
}

/* ------------------------------------------------------------ result views */
const dur = (m) => { const x = Math.round(m); return x >= 90 ? `${Math.floor(x / 60)} h ${String(x % 60).padStart(2, "0")} min` : `${x} min`; };
function routeView(r) {
  const kindName = { road: "Road", local: "In town", access: "To the road" };
  return [
    h("div", { class: "headline" }, dur(r.minutes),
      h("span", { class: "sub" }, `${num(r.km)} km · leave ${r.time}${r.rain ? ", raining" : ""}${r.weekend ? ", weekend" : ""} · arrive ${r.arrival}${r.arrival_day ? " (+1 day)" : ""}`)),
    h("p", { class: "small" }, r.cities.join("  →  ")),
    h("ol", { class: "steps" }, r.segments.map((s, i) => h("li", null, h("span", { class: "n" }, i + 1),
      h("span", null, h("strong", null, `${s.from} → ${s.to}`), h("div", { class: "small" }, `${kindName[s.kind] || s.kind} · ${num(s.km)} km${s.estimated ? " · estimate" : ""}`)),
      h("span", { class: "small" }, dur(s.minutes))))),
    facts([["Free-flow time", dur(r.free_flow_minutes)], ["Traffic factor (Yaoundé)", `x${num(r.multiplier, 2)}`]]),
    r.night_minutes > 0 ? h("div", { class: "notice-card amber", role: "status" }, h("b", null, "Night driving"),
      h("p", null, `About ${num(r.night_minutes / 60)} h of this trip falls between 18:30 and 05:30. Consider leaving earlier or splitting the trip.`)) : null,
    ...(r.notes || []).filter((n) => !n.startsWith("About")).map((n) => h("p", { class: "small" }, n)),
    r.expanded_dijkstra != null ? hood("", "A*", `looked at ${r.expanded_astar} towns; plain Dijkstra needed ${r.expanded_dijkstra}.`) : null,
  ];
}function planView(p) {
  return [
    h("div", { class: "headline" }, dur(p.total_minutes),
      h("span", { class: "sub" }, `${num(p.km)} km · ` + (p.saved_minutes > 0.5 ? `${dur(p.saved_minutes)} less than your order` : "your order was already the best"))),
    h("ol", { class: "steps" }, p.legs.map((l, i) => h("li", null, h("span", { class: "n" }, i + 1),
      h("span", null, `${l.from_name} → ${l.to_name}`), h("span", { class: "small" }, dur(l.minutes))))),
    hood("ga", "Genetic algorithm", `tried ${p.evaluations} orders. ` +
      (p.optimal_minutes != null ? `Exhaustive check: best possible is ${num(p.optimal_minutes)} min, GA found ${num(p.total_minutes)} min. ` : "") +
      `Greedy nearest-stop order: ${num(p.greedy_minutes)} min.`),
    sparkline(p.history, "#805812", "Best trip time by generation"),
  ];
}
function departureView(d) {
  const W = 560, H = 190, pl = 40, pb = 26, pt = 12, pr = 12;
  const hs = d.profile.map((x) => x.hour), ms = d.profile.map((x) => x.minutes);
  const x0 = Math.min(...hs), x1 = Math.max(...hs), y1 = Math.max(...ms) * 1.1, y0 = 0;
  const X = (v) => pl + ((v - x0) / (x1 - x0 || 1)) * (W - pl - pr);
  const Y = (v) => H - pb - ((v - y0) / (y1 - y0)) * (H - pb - pt);
  const svg = s("svg", { class: "chart", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Trip time by departure hour" });
  svg.append(s("polyline", { points: d.profile.map((p) => `${X(p.hour)},${Y(p.minutes)}`).join(" "), fill: "none", stroke: "#2463a2", "stroke-width": 2.5 }));
  d.profile.forEach((p) => {
    if (p.hour % 3 === 0) svg.append(s("text", { x: X(p.hour), y: H - 8, "text-anchor": "middle", "font-size": 11, fill: "#69716f" }, fmtHour(p.hour)));
  });
  [0, y1 / 2, y1].forEach((v) => svg.append(s("text", { x: 4, y: Y(v) + 4, "font-size": 11, fill: "#69716f" }, Math.round(v))));
  svg.append(s("circle", { cx: X(d.best_hour), cy: Y(d.best_minutes), r: 6, fill: "#27845a", stroke: "#191d23" }));
  return [
    h("div", { class: "headline" }, d.best_time, h("span", { class: "sub" }, `is the best time to leave: ${dur(d.best_minutes)} for ${num(d.km)} km, arriving ${d.arrival}${d.arrival_day ? " (+1 day)" : ""}`)),
    svg,
    h("p", { class: "small" }, "Minutes on the road by departure hour. The green dot is the best pick" + (d.all_in_daylight === false ? " (every option includes night driving)." : ", chosen to avoid night driving.")),
    facts([["Best", dur(d.best_minutes)], ["Worst hour", dur(d.worst_minutes)], ["Free-flow", dur(d.free_flow_minutes)]]),
    h("p", { class: "small" }, `Scanned ${d.evaluations} departure times, every 15 minutes between 05:00 and 22:00.`),
  ];
}
function pathView(p) {
  if (p.already_qualified) return [h("div", { class: "headline" }, "Ready", h("span", { class: "sub" }, `you already have every core skill for ${p.role_name}`))];
  const mx = Math.max(...p.steps.map((x) => x.base_weeks));
  return [
    h("div", { class: "headline" }, `${num(p.total_weeks)} weeks`, h("span", { class: "sub" }, `to become a ${p.role_name.toLowerCase()}`)),
    h("ol", { class: "steps" }, p.steps.map((st, i) => h("li", null, h("span", { class: "n" }, i + 1),
      h("span", null, h("strong", null, st.name), st.required_by_role ? "" : h("span", { class: "small" }, "  (prerequisite)"),
        h("div", { class: "bar" }, h("i", { style: `width:${(st.weeks / mx) * 100}%` }))),
      h("span", { class: "small" }, `${num(st.weeks)}w`, st.discount_pct ? ` (-${st.discount_pct}%)` : "")))),
    h("p", { class: "small" }, "Skills get cheaper to learn when you already know related ones, so the order matters."),
    facts([["This order", `${num(p.total_weeks)} weeks`], ["Naive order", `${num(p.naive_weeks)} weeks`]]),
    hood("", "A*", `searched ${p.expanded_astar} states; plain Dijkstra searched ${p.expanded_dijkstra}.`),
  ];
}
function studyView(p) {
  const gained = p.qualified_after.filter((t) => !p.qualified_before.includes(t));
  return [
    h("div", { class: "headline" }, `${num(p.used_weeks)} of ${num(p.budget_weeks)} weeks`, h("span", { class: "sub" }, "of study planned")),
    p.skills.length ? h("ol", { class: "steps" }, p.skills.map((k, i) => h("li", null, h("span", { class: "n" }, i + 1), h("strong", null, k.name), h("span", { class: "small" }, `${k.weeks}w`))))
      : h("p", { class: "small" }, "Nothing useful fits in that time. Try more weeks."),
    gained.length ? h("p", null, h("strong", null, "Jobs you would qualify for: "), gained.join(", ")) : null,
    h("p", { class: "small" }, "Already qualified for: " + (p.qualified_before.join(", ") || "none yet")),
    hood("ga", "Genetic algorithm", `job-market score ${p.value_ga} versus ${p.value_greedy} for a greedy plan (${p.value_start} before studying). ${p.evaluations} plans tried.`),
    sparkline(p.history, "#805812", "Best plan score by generation"),
  ];
}
function jobList(matches) {
  return h("ul", { class: "jobs" }, matches.map((j) => h("li", null,
    h("div", { class: "top" }, h("strong", null, `${j.title} `, h("span", { class: "small" }, j.city)), h("span", { class: "tag " + j.fit }, `${Math.round(j.probability * 100)}% ${j.fit}`)),
    h("div", { class: "bar" }, h("i", { style: `width:${j.probability * 100}%` })),
    h("span", { class: "small" }, j.missing_names.length ? "Missing: " + j.missing_names.join(", ") : "You have every required skill"))));
}
function matchView(m) {
  if (!m.matches.length) return [h("h3", null, "Your next opportunities"), h("p", { class: "empty" }, "No recommendations yet — nothing is missing."), h("p", { class: "small" }, "Add your skills, experience or education for a more useful match.")];
  return [
    h("h3", null, "Your next opportunities"),
    h("p", { class: "small" }, "Illustrative matches, not hiring odds."),
    jobList(m.matches.slice(0, 8)),
    hood("nn", "Neural network", "estimates the chance of being shortlisted from skill coverage, experience and education."),
    hood("pso", "Particle swarm", "fitted a plain weighted scorer for comparison; its weights: " +
      Object.entries(m.linear_weights).map(([k, v]) => `${k} ${num(v, 2)}`).join(", ") + "."),
  ];
}
function triageView(t) {
  const lead = h("div", { class: "level " + t.level }, h("p", { class: "small" }, "! " + t.level_label.toUpperCase()), h("h2", null, t.advice), h("p", { class: "small" }, t.reason),
    t.level === "emergency" ? h("p", null, "Do not wait for this tool to finish. Contact local emergency services or go to the nearest emergency department.") : null);
  const out = [];
  if (t.facility) {
    out.push(h("h3", null, `Find care near you: ${t.facility.names[t.facility.names.length - 1]}`),
      mapEl(t.facility.path),
      facts([["Travel time", `${Math.round(t.facility.minutes)} min`], ["Distance", `${t.facility.km} km`]]),
      h("p", { class: "small" }, "Other options: " + (t.facility.alternatives || []).slice(1).map((a) => `${a.name} (${Math.round(a.minutes)} min)`).join(", ")),
      hood("", "A*", `found it after expanding ${t.facility.expanded_astar} places.`));
  } else if (t.level !== "self_care") {
    out.push(h("h3", null, "Find care near you"),
      notice("amber", "! LIMITED", "Facility lookup needs a Yaoundé location.",
        "No facility availability or travel time can be confirmed here. If urgent, do not wait for a route estimate.",
        h("button", { type: "button", class: "ghost", onclick: () => SHOW_PANEL("trip") }, "Find a hospital in Trips ↗")));
  }
  const pr = t.probabilities;
  out.push(h("div", { class: "hood nn" }, h("b", null, "Neural network: "), `self-care ${Math.round(pr.self_care * 100)}%, clinic ${Math.round(pr.clinic * 100)}%, emergency ${Math.round(pr.emergency * 100)}%. `,
    t.red_flags.length ? "Warning signs skip the model and always mean emergency." : "Thresholds were tuned by particle swarm so missed serious cases cost more than extra visits."));
  out.push(h("p", { class: "small" }, t.disclaimer));
  return h("div", { class: "stack" }, lead, h("div", { class: "card result" }, ...out));
}
function questionsCard(q) {
  const mx = Math.max(...q.importance.map((i) => i.extra_cost)) || 1;
  const top = q.importance.slice(0, 8);
  return [
    h("h3", null, "Which questions matter most?"),
    h("p", { class: "small" }, "Extra triage cost when a symptom is not asked about. Bigger means more useful."),
    h("ul", { class: "jobs" }, top.map((i, n) => h("li", null, h("div", { class: "top" }, h("span", null, i.label),
      h("span", { class: "small" }, n === 0 ? "Highest" : "Context")), h("div", { class: "bar" + (n === 0 ? " sun" : "") }, h("i", { style: `width:${(i.extra_cost / mx) * 100}%` }))))),
    hood("ga", "Genetic algorithm", `kept ${q.selected.length} of ${q.importance.length} questions; triage cost ${num(q.cost_selected, 3)} versus ${num(q.cost_all, 3)} with all of them.`),
    h("p", { class: "small" }, "Importance explains the example model. It does not measure medical risk."),
  ];
}

/* ------------------------------------------------------------------- queue */
function gridSvg() {
  const Q = META.queue, C = 22;
  const walls = new Set(Q.walls.map((w) => w.join(",")));
  const svg = s("svg", { class: "grid-svg", viewBox: `0 0 ${Q.cols * C} ${Q.rows * C}`, role: "img", "aria-label": "Campus map. Click a free cell to set where you are." });
  for (let r = 0; r < Q.rows; r++) for (let c = 0; c < Q.cols; c++) {
    const wall = walls.has(r + "," + c);
    const rect = s("rect", { class: wall ? "wall" : "cell", x: c * C, y: r * C, width: C, height: C, rx: 3 });
    if (!wall) rect.addEventListener("click", () => { QUEUE.cell = [r, c]; redrawGrid(); });
    svg.append(rect);
  }
  const path = QUEUE.path;
  if (path && path.length) svg.append(s("polyline", { class: "walk", points: path.map(([r, c]) => `${c * C + C / 2},${r * C + C / 2}`).join(" ") }));
  Q.counters.forEach((k) => {
    const best = QUEUE.best === k.id;
    svg.append(s("rect", { class: "counter" + (best ? " best" : ""), x: k.cell[1] * C + 1, y: k.cell[0] * C + 1, width: C - 2, height: C - 2, rx: 6 }));
    svg.append(s("text", { class: best ? "best" : "", x: k.cell[1] * C + C / 2, y: k.cell[0] * C + C / 2 }, k.id.replace("C", "0")));
  });
  svg.append(s("circle", { class: "here", cx: QUEUE.cell[1] * C + C / 2, cy: QUEUE.cell[0] * C + C / 2, r: 7 }));
  return svg;
}
function redrawGrid() {
  const old = $("#queue-grid svg");
  if (old) old.replaceWith(gridSvg());
}
function queueBody() {
  const q = {};
  META.queue.counters.forEach((c) => (q[c.id] = Number($("#q-" + c.id).value) || 0));
  return q;
}

/* ------------------------------------------------------------------- shell */
const PANELS = ["chat", "career", "recruiter", "trip", "health", "queue", "models"];
let SHOW_PANEL = () => {};
function initTabs() {
  const tabs = document.querySelectorAll(".tab");
  const show = (name) => {
    tabs.forEach((t) => (t.dataset.panel === name ? t.setAttribute("aria-current", "page") : t.removeAttribute("aria-current")));
    document.querySelectorAll(".panel").forEach((p) => (p.hidden = p.id !== "panel-" + name));
    const t = [...tabs].find((x) => x.dataset.panel === name);
    $("#crumb").textContent = t ? t.textContent.trim() : name;
    if (name === "models") loadModels();
    history.replaceState(null, "", "#" + name);
    document.dispatchEvent(new CustomEvent("panelshown", { detail: name }));
  };
  SHOW_PANEL = show;
  tabs.forEach((t) => t.addEventListener("click", () => show(t.dataset.panel)));
  const start = location.hash.slice(1).split("=")[0] === "shared" ? "trip" : location.hash.slice(1);
  show(PANELS.includes(start) ? start : "chat");
  return show;
}

function settingsDialog() {
  const input = h("input", { type: "password", autocomplete: "off", placeholder: "API key", value: store.get("cn_api_key") || "", "aria-label": "API key" });
  const current = profileId();
  const prof = h("input", { type: "text", autocomplete: "off", spellcheck: "false", value: current, "aria-label": "Itinerary profile ID" });
  dialog(h("h3", null, "Connection settings"),
    h("p", { class: "small" }, "The key is kept only in this browser and sent as X-API-Key. Conversations live on the server for 24 hours; use Forget this conversation to remove one now."),
    h("label", null, "API key", input),
    h("label", null, "Itinerary profile ID", prof),
    h("p", { class: "small" }, "Your itineraries belong to this anonymous ID, which is kept in this browser. Paste the same ID in another browser to open them there. Treat it like a password: anyone who has it can read and change those itineraries."),
    h("div", { class: "btns" },
      h("button", { type: "button", class: "primary", onclick: () => {
        if (input.value.trim()) store.set("cn_api_key", input.value.trim()); else store.del("cn_api_key");
        const p = prof.value.trim();
        const changed = p !== current && /^[A-Za-z0-9_-]{16,64}$/.test(p);
        if (changed) store.set("cn_profile", p);
        $("#dlg").close();
        if (changed || !META) location.reload();
        else { CONN.dismissed = false; setConn("ok"); initStatus(); }
      } }, "Save"),
      h("button", { type: "button", class: "ghost", onclick: () => { store.del("cn_api_key"); input.value = ""; } }, "Remove key")));
}
function helpDialog() {
  dialog(h("h3", null, "Help & support"),
    h("p", null, "Ask the Assistant in English or French, or open a module:"),
    h("ul", null, [["Career", "analyse a CV, find a learning path, study plan and job matches"], ["Recruiter", "rank many CVs for one job; you always decide"],
      ["Trips", "routes, best time to leave and stop ordering (road data: Yaoundé sample)"], ["Health", "educational triage, not medical advice"],
      ["Queue", "best service counter and ticket scheduling"], ["Models", "what is behind each recommendation"]].map(([a, b]) => h("li", null, h("b", null, a + ": "), b))),
    h("p", { class: "small" }, "Everything shown is sample or synthetic data unless your administrator connected real data."));
}

async function initStatus() {
  const chip = $("#status-chip");
  try {
    const st = await api("/api/status");
    const llm = st.llm && st.llm.active;
    const offline = llm === "offline";
    chip.className = "status" + (!st.all_ok ? " warn" : offline ? " offline" : "");
    chip.lastChild.textContent = !st.all_ok ? "Service issue" : offline ? "Offline mode" : "AI online";
    chip.title = llm ? `Answering with: ${llm}` : "";
  } catch (e) {
    chip.className = "status bad";
    chip.lastChild.textContent = e.status === 401 ? "Key needed" : "Unreachable";
  }
}

function initChrome() {
  $("#open-settings").addEventListener("click", settingsDialog);
  $("#open-settings-2").addEventListener("click", settingsDialog);
  $("#models-key").addEventListener("click", settingsDialog);
  $("#open-help").addEventListener("click", helpDialog);
  const setLang = (l) => {
    store.set("cn_lang", l);
    document.documentElement.lang = l;
    document.querySelectorAll(".seg [data-lang]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lang === l)));
    $("#rec-lang").value = l;
  };
  document.querySelectorAll(".seg [data-lang]").forEach((b) => b.addEventListener("click", () => setLang(b.dataset.lang)));
  setLang(store.get("cn_lang") || "en");
  initStatus();
}

/* -------------------------------------------------------------------- chat */
function initChat() {
  const log = $("#chat-log"), form = $("#chat-form"), input = $("#chat-input");
  const who = () => h("div", { class: "who" }, h("span", { class: "avatar" }, "AI"), "Career Navigator");
  const addUser = (text) => { log.append(h("div", { class: "msg user" }, text)); log.scrollTop = log.scrollHeight; };
  const addBot = (...kids) => { const m = h("div", { class: "msg bot" }, who(), ...kids); log.append(m); log.scrollTop = log.scrollHeight; return m; };
  let showFirst = !store.get("cn_seen");
  store.set("cn_seen", "1");
  const welcome = () => {
    const first = showFirst;
    showFirst = false;
    return addBot(first ? h("p", { class: "eyebrow" }, "FIRST TIME HERE") : null,
      h("p", null, "Hi! Ask me about routes in Cameroon, careers, symptoms or service-desk queues. Say \"help\" to see examples."));
  };
  welcome();
  const ex = $("#chat-examples");
  META.examples.slice(0, 4).forEach((t) => ex.append(h("button", { type: "button", onclick: () => { input.value = t; form.requestSubmit(); } }, t)));

  const showCtx = () => {
    const c = CHAT_CTX, chips = [];
    (c.skills || []).forEach((k) => chips.push(h("span", { class: "chip", "aria-pressed": "true" }, skillName(k))));
    (c.symptoms || []).forEach((x) => chips.push(h("span", { class: "chip" }, x.replace(/_/g, " "))));
    if (c.location) chips.push(h("span", { class: "chip" }, placeName(c.location)));
    if (c.age) chips.push(h("span", { class: "chip" }, "Age group: " + c.age));
    $("#chat-ctx").replaceChildren(...(chips.length ? chips : [h("span", { class: "small" }, "Nothing yet. Tell me what you know.")]));
  };
  const forgetCtx = () => { CHAT_CTX = {}; showCtx(); };
  const forgetAll = async () => {
    if (SESSION_ID) { try { await fetch("/api/chat/" + encodeURIComponent(SESSION_ID), { method: "DELETE", headers: authHeaders() }); } catch (e) { /* offline */ } }
    SESSION_ID = null; CHAT_CTX = {}; log.replaceChildren(); welcome(); showCtx();
    $("#chat-sub").textContent = "Today · A fresh start";
  };
  $("#chat-forget-ctx").addEventListener("click", forgetCtx);
  const confirmForget = () => {
    if (!SESSION_ID && log.children.length <= 1) { forgetAll(); return; }
    dialog(h("h3", null, "Forget this conversation?"),
      h("p", null, "This removes the conversation context. You will start fresh next time."),
      h("p", { class: "small" }, "This action cannot be undone."),
      h("div", { class: "btns" },
        h("button", { type: "button", class: "ghost", onclick: () => $("#dlg").close() }, "Keep conversation"),
        h("button", { type: "button", class: "danger", onclick: () => { $("#dlg").close(); forgetAll(); } }, "Forget conversation")));
  };
  $("#chat-forget").addEventListener("click", confirmForget);
  $("#chat-new").addEventListener("click", confirmForget);

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    input.value = "";
    addUser(text);
    const wait = addBot(h("p", { class: "small" }, "Thinking…"));
    await run(form, wait, async () => {
      const r = await api("/api/chat", { message: text, session_id: SESSION_ID, profile: CHAT_CTX.skills ? { skills: CHAT_CTX.skills } : undefined });
      SESSION_ID = r.session_id || SESSION_ID;
      CHAT_CTX = r.context || CHAT_CTX;
      const extra = [];
      const d = r.data;
      if (d && d.kind === "route" && d.route.geometry) {
        extra.push(lineMap(d.route.geometry, d.route.waypoints));
        if (r.model !== "offline") extra.push(h("div", { class: "verified" }, h("b", null, "✓ Route planner: "),
          `${dur(d.route.minutes)} · ${num(d.route.km)} km · ${d.route.cities.join(" → ")}`, d.route.night_minutes > 0 ? ` · ${num(d.route.night_minutes / 60)} h at night` : ""));
      }
      if (d && d.kind === "plan" && d.plan.geometry) {
        extra.push(lineMap(d.plan.geometry, d.plan.waypoints));
        if (r.model !== "offline") extra.push(h("div", { class: "verified" }, h("b", null, "✓ Route planner: "), `${dur(d.plan.total_minutes)} · ${num(d.plan.km)} km · ${d.plan.order_names.join(" → ")}`));
      }
      if (d && d.kind === "triage" && d.triage.facility) extra.push(mapEl(d.triage.facility.path));
      const meta = r.model === "offline"
        ? `○ Offline mode${r.intent ? " · understood as " + r.intent.replace(/_/g, " ") : ""}`
        : `Answered by ${/ollama/i.test(r.model) ? "local model" : r.model}${(r.tool_calls || []).length ? " · used " + [...new Set(r.tool_calls.map((t) => t.name))].join(", ") : ""}${r.degraded ? " · AI model unavailable, fell back" : " · No fallback used"}`;
      wait.replaceChildren(who(), h("p", null, r.reply), ...extra, h("span", { class: "meta" }, meta));
      $("#chat-sub").textContent = "Today · " + text.slice(0, 40);
      log.scrollTop = log.scrollHeight;
      showCtx();
    });
    input.focus();
  });
}

/* ------------------------------------------------------------------ career */
const LANG_NAMES = { fr: "French", en: "English" };
function initCareer() {
  const st = { tab: "cv", skills: new Set(), analysis: null, edited: false, file: null };
  const form = $("#career-form"), box = $("#career-result"), tabs = $("#career-tabs");
  fill($("#career-role"), META.career.roles);
  const fileline = $("#career-fileline");
  const showFile = () => fileline.replaceChildren(...(st.file ? [h("div", { class: "fileline" }, h("span", null, st.file.name),
    h("button", { type: "button", "aria-label": "Remove file", onclick: () => { st.file = null; showFile(); } }, "×")),
    h("p", { class: "small ok" }, "✓ Ready to analyse")] : []));
  dropzone($("#career-drop"), $("#career-file"), (files) => { st.file = files[0]; showFile(); });

  const have = () => [...st.skills];
  const profile = () => ({ have: have(), years: Number($("#career-years").value) || 0, education: $("#career-edu").value });

  function cvView(a) {
    const conf = (k, label) => (a.confidence[k] >= 0.7 ? h("span", { class: "conf-ok" }, "✓ High confidence") : h("span", { class: "conf-warn" }, "! Verify " + label));
    const chips = a.skills.map((k) => h("span", { class: "chip", "aria-pressed": String(!k.implied) }, k.implied ? `? ${k.name} · implied` : k.name));
    const head = h("div", { class: "card result" },
      h("div", { class: "card-head" }, h("div", null, h("h3", null, "Here is what your CV tells us"), h("p", { class: "small" }, "Review the reading before using your recommendations.")),
        a.to_verify.length ? h("span", { class: "pill-warn" }, `! ${a.to_verify.length} to verify`) : null),
      h("div", null, h("p", { class: "eyebrow" }, "SKILLS FOUND"), h("div", { class: "chips", style: "margin-top:8px" }, chips)),
      h("hr"),
      h("div", { class: "cols3" },
        h("div", null, h("small", null, "Experience"), h("b", null, a.years_detected == null ? "Not found" : `${num(a.years_detected)} years`), conf("years", "years")),
        h("div", null, h("small", null, "Education"), h("b", null, cap(a.education)), a.education_detected ? conf("degree", "degree") : h("span", { class: "conf-warn" }, "! Verify degree")),
        h("div", null, h("small", null, "Languages"), h("b", null, a.languages.map((l) => LANG_NAMES[l] || l).join(" · ") || "Not found"), conf("languages", "proficiency"))),
      a.experiences.length ? h("div", null, h("p", { class: "eyebrow" }, "WORK HISTORY"),
        h("ul", { class: "small", style: "margin:6px 0 0;padding-left:18px" }, a.experiences.map((e) => h("li", null, `${e.start} → ${e.end} · ${e.title}${e.employer ? " @ " + e.employer : ""}`)))) : null,
      a.reading ? h("p", { class: "small" }, `Read from ${a.reading.method}` + (a.reading.ocr_confidence != null ? `, OCR confidence ${a.reading.ocr_confidence}%` : "") + (a.reading.warnings.length ? " - " + a.reading.warnings.join("; ") : "")) : null);
    const opp = h("div", { class: "card result" }, h("h3", null, "Your next opportunities"), h("p", { class: "small" }, "Illustrative matches, not hiring odds."), jobList(a.top_matches.slice(0, 3)),
      a.skills_to_add_next.length ? h("p", { class: "small" }, "Skills worth adding next: " + a.skills_to_add_next.map((k) => `${k.name} (${k.weeks}w)`).join(", ")) : null);
    const way = h("div", { class: "card dark result" }, h("h3", null, "A practical way forward"), h("p", { class: "small", style: "color:#c8cfce" }, "Computing…"));
    const edit = h("div", { class: "card" }, h("div", { class: "supported" },
      h("div", null, h("b", null, "Assumptions are yours to change."), h("p", { class: "small" }, (a.assumptions.length ? a.assumptions.join(" ") + " " : "") + "Change years or education on the left, then re-run.")),
      h("button", { type: "button", class: "primary", onclick: () => { st.edited = true; $("#career-years").focus(); form.requestSubmit(); } }, "Edit & re-run")));
    api("/api/career/path", { have: a.skills.map((k) => k.id), role: $("#career-role").value }).then((p) => {
      if (p.already_qualified) { way.replaceChildren(h("h3", null, "A practical way forward"), h("p", null, `You already have every core skill for ${p.role_name}.`)); return; }
      way.replaceChildren(h("h3", null, "A practical way forward"), h("p", { class: "small", style: "color:#c8cfce" }, `${p.role_name} · illustrative plan`),
        h("ol", { class: "steps" }, p.steps.slice(0, 5).map((x, i) => h("li", null, h("span", { class: "n" }, i + 1), h("strong", null, x.name), h("span", { class: "small", style: "color:#c8cfce" }, `${num(x.weeks)} weeks`)))),
        h("hr", { style: "border-color:#3a414b" }), h("div", { style: "display:flex;justify-content:space-between" }, h("b", null, `${num(p.total_weeks)} weeks total`),
          h("span", { style: "color:#7edbec" }, `${num(Math.max(0, p.naive_weeks - p.total_weeks))} weeks saved*`)),
        h("p", { class: "small", style: "color:#c8cfce" }, "* Compared with a naive ordering. Matches and estimates shown are examples."));
    }).catch(() => way.replaceChildren(h("h3", null, "A practical way forward"), h("p", { class: "small", style: "color:#c8cfce" }, "Could not compute a learning path.")));
    return [head, h("div", { class: "split2" }, opp, way), edit];
  }

  async function analyse() {
    const pasted = $("#career-paste").value.trim();
    if (!st.file && !pasted) throw new Error("Add a CV first: drop a file or paste its text. Or use the other tabs with your skills.");
    box.replaceChildren(card(h("p", { class: "eyebrow" }, "◌ READING CV"), h("p", null, "Finding skills and experience…")));
    let a;
    try {
      if (st.file) a = await apiFile("/api/career/cv/upload", st.file);
      else {
        const body = { text: pasted };
        if (st.edited) { body.years = Number($("#career-years").value) || 0; body.education = $("#career-edu").value; }
        a = await api("/api/career/cv/analyze", body);
      }
    } catch (err) {
      if (st.file && err.status >= 400 && err.status < 500 && err.status !== 401 && err.status !== 429) {
        err.badge = "! FILE COULD NOT BE READ";
        err.message = `${st.file.name}: ${err.message} Choose another file or paste the text instead.`;
      }
      throw err;
    }
    st.analysis = a;
    st.skills = new Set(a.skills.map((k) => k.id));
    $("#career-years").value = a.years;
    $("#career-edu").value = a.education;
    st.edited = false;
    box.replaceChildren(...cvView(a));
  }

  async function render() {
    if (st.tab === "cv") {
      if (st.analysis) box.replaceChildren(...cvView(st.analysis));
      else box.replaceChildren(card(h("p", { class: "empty" }, "Add a CV or a few skills to see career directions and a learning plan.")));
    } else if (st.tab === "skills") {
      const c = h("div", { class: "chips toggle", style: "max-height:none" });
      chipGroup(c, META.career.skills.map((k) => ({ id: k.id, label: k.name })), have(), (sel) => { st.skills = new Set(sel); });
      box.replaceChildren(card(h("h3", null, "Skills you already have"), h("p", { class: "small" }, "Select them, then open Learning path, Study plan or Job matches."), c));
    } else if (st.tab === "path") {
      box.replaceChildren(card(...pathView(await api("/api/career/path", { have: have(), role: $("#career-role").value }))));
    } else if (st.tab === "plan") {
      box.replaceChildren(card(...studyView(await api("/api/career/plan", { have: have(), weeks: Number($("#career-weeks").value) || 8 }))));
    } else {
      box.replaceChildren(card(...matchView(await api("/api/career/match", profile()))));
    }
  }
  const go = () => run(form, box, async () => { if (st.tab === "cv") await analyse(); else await render(); });
  form.addEventListener("submit", (ev) => { ev.preventDefault(); go(); });
  tabs.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
    st.tab = b.dataset.tab;
    tabs.querySelectorAll("button").forEach((x) => x.setAttribute("aria-selected", String(x === b)));
    $("#career-go").textContent = st.tab === "cv" ? "Analyse my CV →" : "Update results →";
    run(form, box, render);
  }));
}

/* ---------------------------------------------------------------- recruiter */
const DEGREES = ["None", "Baccalauréat", "Bac+2 (BTS/DUT/HND)", "Licence / Bachelor", "Master / Ingénieur", "Doctorat"];
const readB64 = (file) => new Promise((resolve, reject) => {
  const r = new FileReader();
  r.onload = () => resolve(String(r.result).split(",", 2)[1] || "");
  r.onerror = () => reject(new Error("Could not read " + file.name));
  r.readAsDataURL(file);
});

async function downloadReport(ranking, format) {
  const res = await send("/api/career/rank/report", {
    method: "POST", headers: { "Content-Type": "application/json", ...authHeaders() }, body: JSON.stringify({ ranking, format }),
  });
  if (!res.ok) {
    let json = {};
    try { json = await res.json(); } catch (e) { /* not JSON */ }
    throw httpError(res, json);
  }
  const url = URL.createObjectURL(await res.blob());
  const a = h("a", { href: url, download: "ranking." + format });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function initRecruiter() {
  const form = $("#rec-form"), box = $("#rec-result"), list = $("#rec-list");
  const skills = META.career.skills.map((k) => ({ id: k.id, label: k.name }));
  fill($("#rec-job"), [{ id: "custom", name: "Custom criteria" },
    { group: "Postings", items: META.career.jobs.map((j) => ({ id: j.id, name: `${j.title} (${j.city})` })) }]);
  const getMust = chipGroup($("#rec-must"), skills), getNice = chipGroup($("#rec-nice"), skills);
  $("#rec-job").addEventListener("change", () => ($("#rec-custom").hidden = $("#rec-job").value !== "custom"));
  const state = { cands: [], last: null, open: null, tab: "ranked", flash: null };

  api("/api/career/rank/capabilities").then((c) => {
    $("#rec-ocr-note").textContent = c.ocr ? "Scanned PDFs and photos are read with OCR (slower)." : "Scanned PDFs and photos need OCR, which is not installed on this server.";
  }).catch(() => {});

  const drawList = () => list.replaceChildren(...(state.cands.length ? [h("p", { class: "small ok" }, `✓ ${state.cands.length} CV${state.cands.length > 1 ? "s" : ""} added · remove any below`)] : []),
    ...state.cands.map((c, i) => h("div", { class: "fileline" },
      h("span", null, c.filename || c.id), h("button", { type: "button", "aria-label": "Remove " + (c.filename || c.id),
        onclick: () => { state.cands.splice(i, 1); drawList(); } }, "×"))));
  dropzone($("#rec-drop"), $("#rec-files"), async (files) => {
    for (const f of files) {
      try { state.cands.push({ id: f.name + "#" + state.cands.length, filename: f.name, file_b64: await readB64(f) }); }
      catch (err) { box.replaceChildren(h("div", { class: "card" }, h("p", { class: "error", role: "alert" }, err.message))); }
    }
    drawList();
  });
  $("#rec-add").addEventListener("click", () => {
    const text = $("#rec-paste").value.trim();
    if (!text) return;
    state.cands.push({ id: "pasted-" + (state.cands.length + 1), filename: "pasted CV " + (state.cands.length + 1), text });
    $("#rec-paste").value = "";
    drawList();
  });

  const jobSpec = () => {
    const languages = [["fr", "#rec-lang-fr"], ["en", "#rec-lang-en"]].filter(([, sel]) => $(sel).checked).map(([c]) => c);
    if ($("#rec-job").value !== "custom") return { job_id: $("#rec-job").value, languages };
    return { must: getMust(), nice: getNice(), min_years: Number($("#rec-years").value) || 0,
      min_degree: Number($("#rec-degree").value) || 0, languages };
  };
  const rerank = async () => {
    if (!state.last) box.replaceChildren(card(h("p", { class: "eyebrow" }, "◌ READING CVS"), h("p", null, `Reading ${state.cands.length} CV${state.cands.length > 1 ? "s" : ""}…`),
      h("p", { class: "small" }, "You can keep adding files while I work.")));
    const res = await api("/api/career/rank", { job: jobSpec(), lang: $("#rec-lang").value, candidates: state.cands });
    state.last = res;
    box.replaceChildren(...rankView(res));
  };
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    state.tab = "ranked";
    run(form, box, async () => {
      if (!state.cands.length) throw new Error("Add at least one CV first.");
      await rerank();
    });
  });

  function detail(r) {
    const cand = state.cands.find((c) => c.id === r.id) || {};
    const skillBox = h("div", { class: "chips toggle" });
    const pick = chipGroup(skillBox, skills, r.read.skills.filter((k) => !k.implied).map((k) => k.id));
    const years = h("input", { type: "number", min: 0, max: 40, step: 0.5, value: r.read.years == null ? "" : r.read.years });
    const degree = h("select", null, DEGREES.map((d, i) => h("option", { value: i, selected: i === r.read.degree }, d)));
    const lang = (code, label) => h("label", { class: "check" }, h("input", { type: "checkbox", "data-lang": code, checked: r.read.languages.includes(code) }), label);
    const langs = h("div", { class: "row" }, lang("fr", "French"), lang("en", "English"));
    const apply = (validated) => () => run(form, box, async () => {
      cand.corrections = { skills: pick(), years: years.value === "" ? null : Number(years.value),
        degree: Number(degree.value), languages: [...langs.querySelectorAll("input:checked")].map((i) => i.dataset.lang) };
      cand.validated = validated;
      state.open = r.id;
      state.flash = validated ? ["green", "✓ Corrections validated", "Your corrections are saved for this review."]
        : ["blue", "Candidate reading updated.", "You can reopen it."];
      await rerank();
    });
    const reopen = () => run(form, box, async () => { delete cand.corrections; cand.validated = false; state.open = r.id; state.flash = ["blue", "Candidate reading restored.", "The original reading is back."]; await rerank(); });
    const info = r.reading || {};
    return h("div", { class: "rank-detail" },
      h("div", null, h("p", { class: "eyebrow" }, "WHY THIS MATCH"), h("ul", null, r.reasons.map((x) => h("li", null, x)))),
      h("p", { class: "small" }, `Read from ${info.method || "text"}` + (info.ocr_confidence != null ? `, OCR confidence ${info.ocr_confidence}%` : "")
        + (info.warnings && info.warnings.length ? " - " + info.warnings.join("; ") : "")),
      r.read.experiences.length ? h("p", { class: "small" }, "Work history: " + r.read.experiences.map((e) => `${e.title}${e.employer ? " @ " + e.employer : ""} (${e.start} → ${e.end})`).join("; ")) : null,
      r.corrected ? h("p", { class: "small" }, `Corrected by you${r.validated ? " and validated" : ""}. Originally read: ${r.original.skills.length} skills, ${r.original.years == null ? "no years" : r.original.years + " years"}.`) : null,
      h("p", { class: "eyebrow" }, "REVIEW & CORRECT"),
      skillBox, h("div", { class: "row" }, h("label", null, "Years ", years), h("label", null, "Education ", degree)), langs,
      h("div", { class: "btns" },
        h("button", { type: "button", class: "ghost", onclick: apply(false) }, "Recalculate"),
        h("button", { type: "button", class: "primary", onclick: apply(true) }, "Validate"),
        r.corrected ? h("button", { type: "button", class: "link", onclick: reopen }, "Reopen") : null));
  }

  function auditDialog() {
    api("/api/career/audit?limit=50").then((a) => dialog(h("h3", null, "Access log"),
      h("p", { class: "small" }, "Who ranked, exported or read CVs. Counts only: never CV content or file names."),
      h("div", { class: "tablewrap" }, h("table", null, h("thead", null, h("tr", null, ["When", "Action", "Who", "Details"].map((t) => h("th", null, t)))),
        h("tbody", null, a.entries.map((e) => h("tr", null, h("td", null, e.at.replace("T", " ").slice(0, 19)), h("td", null, e.action), h("td", null, e.actor),
          h("td", { class: "small" }, Object.entries(e).filter(([k]) => !["at", "action", "actor", "files"].includes(k))          .map(([k, v]) => `${k}: ${v}`).join(" · ")))))))))
      .catch((err) => dialog(h("p", { class: "error" }, err.message)));
  }

  function rankView(res) {
    const rows = res.ranking.map((r) => {
      const who = r.contact.name || r.filename || r.id;
      const bits = [r.contact.email, r.contact.phone].filter(Boolean).join(" · ");
      const open = state.open === r.id;
      const det = h("tr", { hidden: !open }, h("td", { colspan: 6 }, detail(r)));
      const toggle = h("button", { type: "button", class: "link", "aria-expanded": String(open) }, "Details");
      toggle.addEventListener("click", () => { det.hidden = !det.hidden; toggle.setAttribute("aria-expanded", String(!det.hidden)); });
      const flags = r.to_verify.length ? `${r.to_verify.length} flag${r.to_verify.length > 1 ? "s" : ""}: ${r.to_verify.join(", ")}` : "";
      return [h("tr", { class: "row-main" },
        h("td", null, r.rank),
        h("td", null, h("strong", null, who), bits ? h("div", { class: "small" }, bits) : null,
          r.validated ? h("div", { class: "small" }, "✔ validated") : r.corrected ? h("div", { class: "small" }, "corrected") : null),
        h("td", { class: "score" }, `${Math.round(r.score)}%`, h("div", { class: "bar" }, h("i", { style: `width:${Math.min(100, r.score)}%` }))),
        h("td", null, h("span", { class: "tag " + r.tier }, r.level)),
        h("td", null, `${r.criteria_met} / ${r.criteria_total}`, h("div", { class: "small" }, r.missing.length ? "Missing: " + r.missing.join(", ") : ""), h("div", { class: "small" }, flags)),
        h("td", null, toggle)), det];
    });
    const n = res.ranking.length, un = res.unscored.length;
    const flash = h("div", { class: "flash" });
    if (state.flash) { const [kind, title, text] = state.flash; flash.append(notice(kind, "", title, text)); state.flash = null; }
    const exportReport = async (fmt) => {
      flash.replaceChildren();
      try { await downloadReport(state.last, fmt); }
      catch (err) {
        flash.replaceChildren(notice("red", "", "! Export did not complete", "Your review is unchanged. Try the download again.",
          h("button", { type: "button", class: "ghost", onclick: () => exportReport(fmt) }, "Try again")));
      }
    };
    const tabs = h("div", { class: "tabsbar", role: "tablist" }, [["ranked", `Ranked (${n})`], ["unscored", `Unscored (${un})`]].map(([id, label]) =>
      h("button", { type: "button", role: "tab", "aria-selected": String(state.tab === id), onclick: () => { state.tab = id; box.replaceChildren(...rankView(res)); } }, label)));
    const body = state.tab === "unscored"
      ? (un ? [h("p", { class: "small" }, `${n} of ${n + un} files read`),
        ...res.unscored.map((u) => notice("red", "! FILE COULD NOT BE READ", u.filename || u.id, `${String(u.reason).replace(/\.$/, "")}. This file was not scored and remains visible.`)),
        h("p", { class: "small" }, "Unscored files never disappear from the review. Scan reading depends on server support.")]
        : [h("p", { class: "empty" }, "Every file was read.")])
      : [h("div", { class: "tablewrap" }, h("table", { class: "rank-table" }, h("thead", null, h("tr", null, ["#", "Candidate", "Match", "Level", "Criteria", ""].map((t) => h("th", null, t)))),
        h("tbody", null, rows)))];
    return [
      h("div", { class: "card" },
        h("div", { class: "rank-head" },
          h("div", null, h("h3", null, "Candidate shortlist"), h("p", { class: "small" }, `${res.job.title ? res.job.title + " · " : ""}${n + un} CVs · ${n} ranked · ${un} unscored`),
            h("p", { class: "small" }, Object.entries(res.counts).map(([k, v]) => `${v} ${k}`).join(" · ") + (res.model.used ? (res.model.meta && res.model.meta.data === "synthetic" ? " · trained model (generated CVs: a demo)" : " · trained model") : " · explained rules"))),
          h("div", { class: "btns" },
            h("button", { type: "button", class: "ghost", onclick: () => exportReport("pdf") }, "↓ PDF"),
            h("button", { type: "button", class: "ghost", onclick: () => exportReport("csv") }, "↓ CSV"),
            h("button", { type: "button", class: "link", onclick: auditDialog }, "Access log ↗"))),
        flash, tabs, ...body,
        h("p", { class: "small", style: "margin-top:12px" }, res.notice)),
    ];
  }
}

/* ------------------------------------------------------------------- health */
function initHealth() {
  $("#health-notice").textContent = META.health.disclaimer;
  const g1 = chipGroup($("#health-symptoms"), META.health.symptoms);
  const live = $("#health-live");
  const g2 = chipGroup($("#health-red"), META.health.red_flags, [], (sel) => {
    if (!sel.length) { live.replaceChildren(); return; }
    const names = sel.map((id) => (META.health.red_flags.find((x) => x.id === id) || {}).label || id);
    live.replaceChildren(h("div", { class: "emergency", role: "alert" }, h("span", { class: "badge" }, "! EMERGENCY"),
      h("h3", null, "Seek emergency care now."),
      h("p", null, `${names.join(", ")} selected. Do not wait for this tool to finish. Contact local emergency services or go to the nearest emergency department.`)));
  });
  fill($("#health-age"), META.health.ages.map((a) => ({ id: a, name: cap(a) })), "adult");
  const lands = META.places.filter((p) => p.type === "landmark");
  fill($("#health-loc"), [{ id: "", name: "Do not share" }, ...lands], "bastos");
  const box = $("#health-result"), form = $("#health-form");
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    run(form, box, async () => box.replaceChildren(triageView(await api("/api/health/triage", {
      symptoms: [...g1(), ...g2()], age: $("#health-age").value, days: Number($("#health-days").value) || 0,
      location: $("#health-loc").value }))));
  });
  api("/api/health/questions", {}).then((q) => $("#health-questions").replaceChildren(...questionsCard(q)))
    .catch((e) => $("#health-questions").replaceChildren(h("h3", null, "Which questions matter most?"), h("p", { class: "error" }, e.message)));
}

/* -------------------------------------------------------------------- queue */
function initQueue() {
  fill($("#queue-service"), META.queue.services.map((x) => ({ id: x, name: cap(x) })));
  const lens = $("#queue-lens");
  META.queue.counters.forEach((c, i) => lens.append(h("label", null, h("span", null, `0${i + 1}  ${c.services.map(cap).join(", ")}`),
    h("input", { id: "q-" + c.id, type: "number", min: 0, max: 40, value: META.queue.default_queue[c.id], "aria-label": "People waiting at counter " + c.id }))));
  const box = $("#queue-result"), form = $("#queue-form");
  const out = h("div", { class: "stack" });
  const gridCard = h("div", { class: "card" }, h("h3", null, "A clear path to your counter"), h("p", { class: "small" }, "Click a walkable cell to change your starting point. Sample campus."),
    h("div", { id: "queue-grid", style: "margin-top:12px" }, gridSvg()),
    h("p", { class: "small" }, "● your start  ▬ walking path  ■ walls · illustrative campus layout"));
  box.replaceChildren(gridCard, out);
  const view = (...nodes) => out.replaceChildren(...nodes.flat());

  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    run(form, out, async () => {
      const r = await api("/api/queue/recommend", { service: $("#queue-service").value, cell: QUEUE.cell,
        queue: queueBody(), priority: Number($("#queue-priority").value) });
      QUEUE.path = r.best.walk.path; QUEUE.best = r.best.counter; redrawGrid();
      view(h("div", { class: "summary-dark" },
        h("div", null, h("span", { class: "badge" }, "COUNTER " + r.best.counter.replace("C", "0")), h("b", null, cap($("#queue-service").value))),
        h("div", null, h("b", null, `${num(r.best.walk_minutes)} min`), h("small", null, "walk")),
        h("div", null, h("b", null, `${num(r.best.wait_minutes)} min`), h("small", null, "wait")),
        h("div", null, h("b", null, r.best.queue_length), h("small", null, "people ahead"))),
        card(h("h3", null, "All counters"), h("div", { class: "tablewrap" }, h("table", null,
          h("thead", null, h("tr", null, ["Counter", "People ahead", "Walk", "Wait", "Total"].map((t) => h("th", null, t)))),
          h("tbody", null, r.options.map((o) => h("tr", null, h("td", null, o.counter), h("td", null, o.queue_length),
            h("td", null, `${num(o.walk_minutes)} min`), h("td", null, `${num(o.wait_minutes)} min`), h("td", null, h("strong", null, `${num(o.total_minutes)} min`))))))),
          hood("", "A*", `walked the campus grid with ${r.best.walk.expanded_astar} cells expanded; plain Dijkstra needed ${r.best.walk.expanded_dijkstra}.`),
          hood("nn", "Neural network", `predicted ${num(r.best.per_ticket_minutes)} min per ticket at this time of day, which turns queue length into waiting time.`)));
    });
  });
  $("#queue-schedule-btn").addEventListener("click", () => run(form, out, async () => {
    const r = await api("/api/queue/schedule", {});
    QUEUE.path = null; QUEUE.best = null; redrawGrid();
    const mx = Math.max(r.weighted_wait_fifo, r.weighted_wait_ga) || 1;
    const bar = (label, v, cls) => h("div", { class: "barrow" }, h("span", null, label), h("div", { class: "track " + cls }, h("i", { style: `width:${(v / mx) * 100}%` })), h("b", null, `${num(v)} min`));
    view(card(h("div", { class: "card-head" }, h("div", null, h("h3", null, "Make the whole queue work better"), h("p", { class: "small" }, "Sample weighted waiting time · lower is better")),
      h("span", { class: "tag strong" }, `↓ ${r.improvement_vs_fifo_pct}% improvement`)),
      bar("Before", r.weighted_wait_fifo, "before"), bar("Optimised", r.weighted_wait_ga, ""),
      facts([["Shortest job first", `${num(r.weighted_wait_wspt)} min`]]),
      h("p", { class: "small" }, "Average wait weighted by priority, for 10 demo tickets. Before / after values are simulated, not live queue times."),
      h("div", { class: "tablewrap" }, h("table", null,
        h("thead", null, h("tr", null, ["Ticket", "Service", "Priority", "Counter", "Starts", "Waits"].map((t) => h("th", null, t)))),
        h("tbody", null, r.plan.map((p) => h("tr", null, h("td", null, p.ticket), h("td", null, p.service), h("td", null, p.priority),
          h("td", null, p.counter), h("td", null, `${num(p.start)} min`), h("td", null, `${num(p.wait)} min`)))))),
      hood("ga", "Genetic algorithm", `searched ${r.evaluations} serving orders, starting from first-come-first-served and shortest-job-first.`),
      sparkline(r.history, "#805812", "Average weighted wait by generation")));
  }));
  $("#queue-tune-btn").addEventListener("click", () => run(form, out, async () => {
    out.replaceChildren(card(h("p", { class: "small" }, "Simulating queue days. This takes a few seconds...")));
    const r = await api("/api/queue/tune", {});
    view(card(h("div", { class: "headline" }, `${num(r.objective_tuned)} vs ${num(r.objective_fifo)}`, h("span", { class: "sub" }, "score on unseen simulated days (lower is better)")),
      facts([["Weight on waiting time", num(r.params.wait_weight, 2)], ["Weight on priority", num(r.params.priority_weight, 2)], ["Weight on short jobs", num(r.params.duration_weight, 2)]]),
      h("p", { class: "small" }, r.note),
      hood("pso", "Particle swarm", `tested ${r.evaluations} rule settings on simulated days and compared the best against first come, first served on days it had never seen.`),
      sparkline(r.history, "#27845a", "Best score by iteration")));
  }));
}

/* ------------------------------------------------------------------- models */
const MODEL_SPECS = [
  { k: "traffic", title: "Traffic", sub: "Travel-time estimation", cat: "everyday", label: "Error · MAE", note: "Lower is better", val: (m) => m.mae_vs_truth, fmt: (v) => num(v, 3) },
  { k: "career", title: "Job match", sub: "Candidate-to-role fit", cat: "career", label: "Error · MAE", note: "Lower is better", val: (m) => m.ann_mae_vs_truth, fmt: (v) => num(v, 3) },
  { k: "health", title: "Health", sub: "Educational urgency guidance", cat: "everyday", label: "Accuracy · test", note: "Safety needs clinical validation", val: (m) => m.accuracy_test, fmt: (v) => Math.round(v * 100) + "%" },
  { k: "queue", title: "Queue", sub: "Service-counter recommendations", cat: "everyday", label: "Error · MAE (min)", note: "Lower is better", val: (m) => m.mae_minutes, fmt: (v) => num(v, 2) },
  { k: "intents", title: "Chat intents", sub: "Understanding what you ask", cat: "chat", label: "Accuracy", note: "Higher is better", val: () => null },
  { k: "ranker", title: "Recruiter ranking", sub: "Explainable candidate ranking", cat: "career", label: "AUC · held out", note: "Requires human review", val: (m) => m.test_ranking && m.test_ranking.model && m.test_ranking.model.auc, fmt: (v) => num(v, 2) },
];
const MODEL_FILTERS = [["all", "All models"], ["career", "Career & recruiting"], ["everyday", "Everyday guidance"], ["chat", "Conversations"]];
let modelsLoaded = false;
async function loadModels() {
  if (modelsLoaded) return;
  const list = $("#models-list");
  try {
    const m = await api("/api/models");
    const data = { traffic: m.traffic, career: m.career, health: m.health, queue: m.queue, intents: null, ranker: m.career && m.career.recruiter_ranker };
    let filter = "all", query = "";
    const source = (d) => (d && /synth|generated/i.test((d.note || "") + (d.data || "")) ? "Synthetic data" : "Not reported");
    const draw = () => {
      const shown = MODEL_SPECS.filter((sp) => (filter === "all" || sp.cat === filter) && (sp.title + " " + sp.sub).toLowerCase().includes(query));
      list.replaceChildren(...shown.map((sp) => {
        const d = data[sp.k], v = d ? sp.val(d) : null;
        return h("article", { class: "card mcard" },
          h("header", null, h("span", { class: "num" }, "0" + (MODEL_SPECS.indexOf(sp) + 1)), h("h3", null, sp.title)),
          h("p", { class: "small" }, sp.sub),
          h("div", { class: "metric" }, h("b", null, v == null ? "—" : sp.fmt(v)), h("span", null, sp.label, h("small", null, sp.note))),
          h("dl", null, h("dt", null, "Architecture"), h("dd", null, (d && (d.architecture || (sp.k === "ranker" ? "Logistic regression" : ""))) || "Not reported"),
            h("dt", null, "Training source"), h("dd", null, source(d))));
      }));
      if (!shown.length) list.replaceChildren(h("p", { class: "empty" }, "No model matches."));
    };
    const filters = $("#models-filters");
    const drawFilters = () => filters.replaceChildren(...MODEL_FILTERS.map(([id, name]) => h("button", { type: "button", "aria-pressed": String(filter === id), onclick: () => { filter = id; drawFilters(); draw(); } },
      name, h("span", null, MODEL_SPECS.filter((sp) => id === "all" || sp.cat === id).length))));
    $("#models-search").addEventListener("input", (e) => { query = e.target.value.trim().toLowerCase(); draw(); });
    drawFilters(); draw();
    modelsLoaded = true;
  } catch (err) {
    list.replaceChildren(notice("amber", "", "Connect a registry to view verified metrics.", err.message,
      h("button", { type: "button", class: "ghost", onclick: () => settingsDialog() }, "Connect API key")));
  }
}

/* --------------------------------------------------------------------- boot */
function connectScreen(err) {
  const input = h("input", { type: "password", autocomplete: "off", placeholder: "API key", "aria-label": "API key" });
  const lost = err.status === 0;
  document.querySelector("main").replaceChildren(h("div", { class: "card connect" },
    h("p", { class: "eyebrow" }, lost ? "CONNECTION LOST" : "CONNECT YOUR WORKSPACE"),
    h("h2", null, lost ? "We could not reach the server." : "Enter an API key to use connected services."),
    h("p", { class: "small" }, lost ? "Check your connection, then try again. Nothing was lost."
      : "This server needs a key for its data. The key stays in this browser and is sent as X-API-Key."),
    lost ? h("button", { type: "button", class: "primary", onclick: () => location.reload() }, "Retry connection ↗")
      : h("form", { class: "btns", onsubmit: (ev) => { ev.preventDefault(); if (input.value.trim()) { store.set("cn_api_key", input.value.trim()); location.reload(); } } },
        input, h("button", { class: "primary", type: "submit" }, "Connect")),
    h("p", { class: "small" }, "Only share what you are comfortable with.")));
}
(async function boot() {
  initChrome();
  try {
    META = await api("/api/meta");
  } catch (err) {
    connectScreen(err);
    return;
  }
  initTabs();
  initChat(); initCareer(); initRecruiter(); initTrip(); initItineraries(); initHealth(); initQueue();
})();
