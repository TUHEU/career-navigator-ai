"use strict";

/* ------------------------------------------------------------ Trips: My itineraries and For you
 * Ideas taken from the GlobeTrotter capstone (trips with days, stops and notes; recommendations that explain themselves),
 * rebuilt on this app's journey planner: every itinerary shows the real travel between its stops.
 * Uses helpers from app.js and trips.js (h, s, $, api, run, card, facts, dialog, notice, dur, num, combo, ApiError, store, META).
 */
const PROFILE_KEY = "cn_profile", SHARED_TOKEN = (location.hash.match(/^#shared=([\w-]{16,64})/) || [])[1];
const IT = { trips: [], open: new Set(), loaded: false };

/* An anonymous id kept in this browser: it is what the saved itineraries belong to. */
function profileId() {
  let p = store.get(PROFILE_KEY);
  if (!/^[A-Za-z0-9_-]{16,64}$/.test(p || "")) {
    const bytes = crypto.getRandomValues(new Uint8Array(16));              // works on plain http too, unlike crypto.randomUUID
    p = [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
    store.set(PROFILE_KEY, p);
  }
  return p;
}
const tapi = (path, body = {}) => api("/api/trips/" + path, { profile: profileId(), ...body });

const fmtDate = (iso) => (iso ? new Date(iso + "T00:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "");
const dates = (t) => (t.start_date ? fmtDate(t.start_date) + (t.end_date ? " → " + fmtDate(t.end_date) : "") : t.end_date ? "until " + fmtDate(t.end_date) : "");
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch (e) { /* plain http or denied: fall back */ }
  const ta = h("textarea", { style: "position:fixed;opacity:0" });
  ta.value = text;
  document.body.append(ta);
  ta.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
  ta.remove();
  return ok;
}

function tripAsText(t) {
  const r = t.route, out = [t.title];
  if (dates(t)) out.push(dates(t));
  if (t.description) out.push(t.description);
  r.days.forEach((d) => {
    out.push("", `Day ${d.day}`);
    d.stops.forEach((st) => {
      if (st.leg && !st.leg.error) out.push(`   ↓ ${dur(st.leg.minutes)} · ${num(st.leg.km)} km`);
      out.push(`${st.index + 1}. ${st.name} (${st.city_name || st.city})${st.notes ? " - " + st.notes : ""}`);
    });
  });
  out.push("", `Total travel: ${dur(r.minutes)} · ${num(r.km)} km`, "Made with Career Navigator AI");
  return out.join("\n");
}

/* ----------------------------------------------------------------- one itinerary, read as a timeline */
function legView(l) {
  if (l.error) return h("div", { class: "leg bad" }, h("span", { class: "arrow" }, "↓"), "No road route between these two places in the data.");
  return h("div", { class: "leg" + (l.between_days ? " overnight" : "") }, h("span", { class: "arrow" }, "↓"),
    h("b", null, dur(l.minutes)), ` · ${num(l.km)} km`,
    l.cities.length > 2 ? h("span", { class: "small" }, "  via " + l.cities.slice(1, -1).join(", ")) : null,
    l.between_days ? h("span", { class: "tag-s" }, "next day") : null,
    l.estimated ? h("span", { class: "tag-s est" }, "estimate") : null,
    l.night_minutes > 0 && l.minutes > 120 ? h("span", { class: "tag-s night" }, "night driving") : null);
}

function tripView(t, { readonly = false, actions = [] } = {}) {
  const r = t.route;
  const totals = facts([["Driving", dur(r.minutes)], ["Distance", `${num(r.km)} km`], ["Days", String(r.days.length)], ["Towns", String(r.cities.length)]]);
  const days = r.days.map((d) => h("section", { class: "tl-day" },
    h("div", { class: "tl-head" }, h("b", null, `Day ${d.day}`), h("span", { class: "small" }, plural(d.stops.length, "stop", "stops") + (d.minutes ? ` · ${dur(d.minutes)} · ${num(d.km)} km` : ""))),
    d.stops.map((st) => [st.leg ? legView(st.leg) : null,
      h("div", { class: "tl-stop" }, h("span", { class: "n" }, st.index + 1),
        h("div", null, h("b", null, st.name), h("div", { class: "small" }, [st.category && st.category.replace(/_/g, " "), st.city_name].filter(Boolean).join(" · ")),
          st.notes ? h("div", { class: "note" }, h("span", { "aria-hidden": "true" }, "✎ "), st.notes) : null))])));
  return h("div", { class: "stack itin-detail" },
    t.description ? h("p", null, t.description) : null, totals,
    ...(r.warnings || []).map((w) => notice(/night/i.test(w) ? "amber" : "blue", "", w.includes("night") ? "Night driving" : "Good to know", w)),
    r.days.length ? days : h("p", { class: "empty" }, "No stops yet. Edit this itinerary to add places."),
    actions.length ? h("div", { class: "btns" }, actions) : null,
    readonly ? h("p", { class: "small" }, "Shared with you as a read-only view.") : null);
}

/* ----------------------------------------------------------------------------------- the list */
async function loadItins(box = $("#itin-list")) {
  const r = await tapi("list");
  IT.trips = r.trips;
  IT.loaded = true;
  drawItins(box);
}

function drawItins(box = $("#itin-list")) {
  if (!IT.trips.length) {
    box.replaceChildren(h("div", { class: "card empty-state" }, h("h3", null, "No itinerary yet"),
      h("p", { class: "small" }, "Plan a trip with several stops: choose places across Cameroon, give each a day and a note, and see the real driving time between them."),
      h("div", { class: "btns" }, h("button", { type: "button", class: "primary", onclick: () => openEditor(null) }, "Create your first itinerary"),
        h("button", { type: "button", class: "ghost", onclick: () => showTripTab("foryou") }, "Get ideas first"))));
    return;
  }
  box.replaceChildren(...IT.trips.map((t) => itinCard(t)));
}

function itinCard(t) {
  const open = IT.open.has(t.id);
  const body = h("div", { class: "itin-body", hidden: !open });
  const card_ = h("article", { class: "card itin", "data-id": t.id },
    h("div", { class: "itin-head" },
      h("div", null, h("h3", null, t.title),
        h("p", { class: "small" }, [dates(t), plural(t.stops, "stop", "stops"), plural(t.days || 0, "day", "days"), t.cities.slice(0, 4).join(" → ")].filter(Boolean).join(" · ")),
        t.shared ? h("span", { class: "tag-s" }, "shared by link") : null),
      h("button", { type: "button", class: "ghost", "aria-expanded": String(open), onclick: async (e) => {
        const btn = e.currentTarget;
        if (IT.open.has(t.id)) { IT.open.delete(t.id); body.hidden = true; btn.textContent = "View"; btn.setAttribute("aria-expanded", "false"); return; }
        IT.open.add(t.id); body.hidden = false; btn.textContent = "Hide"; btn.setAttribute("aria-expanded", "true");
        await fillDetail(t.id, body);
      } }, open ? "Hide" : "View")),
    body);
  if (open) fillDetail(t.id, body);
  return card_;
}

async function fillDetail(id, body, flash) {
  body.replaceChildren(h("p", { class: "small" }, "Calculating the route…"));
  try {
    const t = await tapi("get", { id });
    const refresh = async (msg) => { await loadItins(); };
    body.replaceChildren(...(flash ? [flash] : []), tripView(t, { actions: [
      h("button", { type: "button", class: "ghost", onclick: () => openEditor(t) }, "Edit"),
      h("button", { type: "button", class: "ghost", onclick: () => optimise(t, body) }, "Best order of stops"),
      h("button", { type: "button", class: "ghost", onclick: () => { TRIPS.showRoute(t.route.geometry, t.route.waypoints); showTripTab("plan"); } }, "Show on map"),
      h("button", { type: "button", class: "ghost", onclick: async () => { dialog(h("h3", null, "Copied"), h("p", null, (await copyText(tripAsText(t))) ? "The itinerary is in your clipboard, ready to paste into a message." : "Your browser blocked copying. Select the text below.")); } }, "Copy as text"),
      h("button", { type: "button", class: "ghost", onclick: () => shareDialog(t, refresh) }, t.shared ? "Sharing…" : "Share"),
      h("button", { type: "button", class: "danger", onclick: () => deleteDialog(t) }, "Delete")] }));
  } catch (err) {
    body.replaceChildren(errorCard(err instanceof ApiError ? err : new ApiError(err.message, -1), () => fillDetail(id, body)));
  }
}

async function optimise(t, body) {
  try {
    const r = await tapi("optimize", { id: t.id });
    const msg = r.saved_minutes > 0.5 ? `Reordered the stops of each day. Saves about ${dur(r.saved_minutes)} of driving.` : "The order of your stops was already the shortest.";
    await fillDetail(t.id, body, notice("green", "", "✓ Best order", msg));
  } catch (err) { body.prepend(errorCard(err instanceof ApiError ? err : new ApiError(err.message, -1))); }
}

function deleteDialog(t) {
  dialog(h("h3", null, `Delete "${t.title}"?`), h("p", null, "The itinerary and its notes are removed. A share link stops working."), h("p", { class: "small" }, "This action cannot be undone."),
    h("div", { class: "btns" }, h("button", { type: "button", class: "danger", onclick: async () => {
      $("#dlg").close();
      try { await tapi("delete", { id: t.id }); IT.open.delete(t.id); await loadItins(); } catch (e) { dialog(h("p", { class: "error" }, e.message)); }
    } }, "Delete itinerary")));
}

function shareDialog(t, done) {
  const render = (token) => {
    const link = token ? `${location.origin}/#shared=${token}` : "";
    const input = h("input", { type: "text", readonly: true, value: link, "aria-label": "Share link" });
    dialog(h("h3", null, "Share this itinerary"),
      token ? [h("p", null, "Anyone who opens this link can read the itinerary (not change it)."), input,
        h("p", { class: "small" }, "They need access to this app as well" + (store.get("cn_api_key") !== null ? ", including its key." : "."))]
        : h("p", null, "Create a read-only link you can send to friends and family."),
      h("div", { class: "btns" },
        token ? [h("button", { type: "button", class: "primary", onclick: async (e) => { const ok = await copyText(link); e.currentTarget.textContent = ok ? "Copied ✓" : "Select and copy"; input.select(); } }, "Copy link"),
          h("button", { type: "button", class: "ghost", onclick: async () => { await tapi("share", { id: t.id, enable: false }); t.shared = false; render(null); done(); } }, "Stop sharing")]
          : h("button", { type: "button", class: "primary", onclick: async () => { const r = await tapi("share", { id: t.id, enable: true }); t.shared = true; render(r.share_token); done(); } }, "Create link")));
  };
  render(t.share_token || null);
}

/* ------------------------------------------------------------------------------------ the editor */
function openEditor(trip, prefill = []) {
  const ed = { id: trip && trip.id, stops: (trip ? trip.stops : prefill).map((s) => ({ place: s.place || s.id, name: s.name, city_name: s.city_name || "", category: s.category || "", day: s.day || 1, notes: s.notes || "" })) };
  const title = h("input", { type: "text", maxlength: 120, value: trip ? trip.title : "", placeholder: "For example: Christmas in the West", "aria-label": "Title" });
  const desc = h("textarea", { rows: 2, maxlength: 1000, placeholder: "What is this trip about? (optional)", "aria-label": "Description" }, trip ? trip.description : "");
  const start = h("input", { type: "date", value: trip ? trip.start_date : "", "aria-label": "Start date" });
  const end = h("input", { type: "date", value: trip ? trip.end_date : "", "aria-label": "End date" });
  const list = h("div", { class: "ed-stops" });
  const err = h("div", { role: "alert" });
  const lastDay = () => (ed.stops.length ? Math.max(...ed.stops.map((x) => x.day)) : 1);
  const redraw = () => list.replaceChildren(...(ed.stops.length ? ed.stops.map((st, i) => h("div", { class: "ed-stop" },
    h("span", { class: "n" }, i + 1),
    h("div", { class: "ed-main" }, h("b", null, st.name), h("small", null, st.city_name),
      h("input", { type: "text", maxlength: 500, value: st.notes, placeholder: "Note: what to do, book, bring… (optional)", "aria-label": `Note for ${st.name}`, oninput: (e) => (st.notes = e.target.value) })),
    h("label", { class: "ed-day" }, "Day", h("input", { type: "number", min: 1, max: 60, value: st.day, onchange: (e) => (st.day = Math.min(60, Math.max(1, Number(e.target.value) || 1))) })),
    h("div", { class: "ed-move" },
      h("button", { type: "button", "aria-label": "Move up", disabled: i === 0, onclick: () => { [ed.stops[i - 1], ed.stops[i]] = [ed.stops[i], ed.stops[i - 1]]; redraw(); } }, "↑"),
      h("button", { type: "button", "aria-label": "Move down", disabled: i === ed.stops.length - 1, onclick: () => { [ed.stops[i + 1], ed.stops[i]] = [ed.stops[i], ed.stops[i + 1]]; redraw(); } }, "↓"),
      h("button", { type: "button", "aria-label": "Remove " + st.name, onclick: () => { ed.stops.splice(i, 1); redraw(); } }, "×")))) : [h("p", { class: "small" }, "No stops yet. Search a place below and add it.")]));
  const addBox = h("div", { class: "combo" });
  const picker = combo(addBox, { label: "Add a stop", placeholder: "Add a stop: any town, hotel, market, museum…", onchange: (e) => { ed.stops.push({ place: e.id, name: e.name, city_name: e.city_name || "", category: e.category || "", day: lastDay(), notes: "" }); picker.set(null); redraw(); } });
  const save = h("button", { type: "button", class: "primary" }, trip ? "Save changes" : "Create itinerary");
  save.addEventListener("click", async () => {
    err.replaceChildren();
    save.disabled = true;
    try {
      const body = { title: title.value, description: desc.value, start_date: start.value, end_date: end.value, stops: ed.stops.map((x) => ({ place: x.place, day: x.day, notes: x.notes })) };
      const t = ed.id ? await tapi("update", { id: ed.id, ...body }) : await tapi("create", body);
      IT.open.add(t.id);
      $("#itin-editor").hidden = true;
      await loadItins();
    } catch (e) { err.replaceChildren(notice("red", "", "Could not save", e.message)); }
    finally { save.disabled = false; }
  });
  $("#itin-editor").replaceChildren(h("div", { class: "card form" },
    h("h3", null, trip ? "Edit itinerary" : "New itinerary"),
    h("label", null, "Title", title), h("label", null, "Description", desc),
    h("div", { class: "row" }, h("label", null, "Start date", start), h("label", null, "End date", end)),
    h("p", { class: "field-title" }, "Stops, in the order you will visit them"), list, addBox,
    err, h("div", { class: "btns" }, save, h("button", { type: "button", class: "ghost", onclick: () => ($("#itin-editor").hidden = true) }, "Cancel"))));
  $("#itin-editor").hidden = false;
  redraw();
  showTripTab("itins");
  $("#itin-editor").scrollIntoView({ behavior: "smooth", block: "start" });
  title.focus();
}

/* Called from a place's dialog: add that place to an existing itinerary, or start a new one with it. */
async function addToItinerary(place) {
  const stop = { place: place.id, name: place.name, city_name: place.city_name, category: place.category, day: 1, notes: "" };
  try { if (!IT.loaded) await loadItins(); } catch (e) {
    dialog(h("p", { class: "error" }, "Could not load your itineraries: " + e.message));
    return;
  }
  if (!IT.trips.length) { openEditor(null, [stop]); return; }
  dialog(h("h3", null, `Add "${place.name}" to…`),
    h("div", { class: "pick-list" }, IT.trips.map((t) => h("button", { type: "button", class: "ghost", onclick: async () => {
      try {
        const full = await tapi("get", { id: t.id });
        const day = full.stops.length ? Math.max(...full.stops.map((x) => x.day)) : 1;
        await tapi("update", { id: t.id, stops: [...full.stops.map((x) => ({ place: x.place, day: x.day, notes: x.notes })), { place: place.id, day, notes: "" }] });
        $("#dlg").close(); IT.open.add(t.id); await loadItins(); showTripTab("itins");
      } catch (e) { $("#dlg-body").append(notice("red", "", "Could not add it", e.message)); }
    } }, t.title))),
    h("div", { class: "btns" }, h("button", { type: "button", class: "primary", onclick: () => { $("#dlg").close(); openEditor(null, [stop]); } }, "New itinerary")));
}

/* ------------------------------------------------------------------------------------- For you */
function initForYou() {
  const interests = JSON.parse(store.get("cn_interests") || "[]").filter((i) => META.national.interests.includes(i));
  const chosen = new Set(interests);
  const chips = $("#fy-interests");
  META.national.interests.forEach((i) => {
    const b = h("button", { type: "button", class: "chip", "aria-pressed": String(chosen.has(i)) }, cap(i));
    b.addEventListener("click", () => { chosen.has(i) ? chosen.delete(i) : chosen.add(i); b.setAttribute("aria-pressed", String(chosen.has(i))); store.set("cn_interests", JSON.stringify([...chosen])); load(); });
    chips.append(b);
  });
  const select = h("select", { "aria-label": "Town" }, h("option", { value: "" }, "All Cameroon"),
    ...META.national.cities.filter((c) => c.places > 0).sort((a, b) => b.places - a.places).map((c) => h("option", { value: c.id, selected: c.id === "yaounde" }, `${c.name} (${c.places})`)));
  $("#fy-city").replaceChildren(select);
  let seq = 0;
  const load = async () => {
    const mine = ++seq, box = $("#fy-list");
    try {
      const r = await api("/api/trip/places/recommend", { profile: profileId(), interests: [...chosen], city: select.value || undefined, limit: 12 });
      if (mine !== seq) return;
      box.replaceChildren(...(chosen.size ? [] : [h("p", { class: "small fy-hint" }, "Showing what locals like most. Pick some interests to personalise this list.")]),
        ...(r.used_trips ? [h("p", { class: "small fy-hint" }, "Also based on the places in your itineraries.")] : []),
        ...(r.results.length ? r.results.map((p) => h("button", { type: "button", class: "place-card fy-card", onclick: () => placeDialog(p.id, placeActions()) },
          h("span", { class: "fy-score", title: "How well this fits you" }, `${p.score}%`),
          h("b", null, p.name), h("small", null, `${p.category_label} · ${p.city_name}${p.quartier && p.quartier !== p.city_name ? " · " + p.quartier : ""}`),
          h("div", { class: "chips" }, p.reasons.map((w) => h("span", { class: "chip" }, w))),
          p.avg_price_fcfa ? h("small", null, `About ${p.avg_price_fcfa.toLocaleString("en")} FCFA${p.best_time ? " · " + p.best_time : ""}`) : null))
          : [h("p", { class: "empty" }, "No suggestions for this choice yet. Try another town or interest.")]));
    } catch (e) { $("#fy-list").replaceChildren(errorCard(e instanceof ApiError ? e : new ApiError(e.message, -1), load)); }
  };
  select.addEventListener("change", load);
  TRIPS.refreshForYou = load;
  load();
}

const placeActions = () => ({ onFrom: (e) => { TRIPS.setPoint("from", e); showTripTab("plan"); }, onTo: (e) => { TRIPS.setPoint("to", e); showTripTab("plan"); } });

/* ------------------------------------------------------------------------------- tabs and sharing */
function showTripTab(name) {
  document.querySelectorAll("#trips-tabs [data-tt]").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tt === name)));
  $("#trips-plan").hidden = name !== "plan";
  $("#trips-itins").hidden = name !== "itins";
  $("#trips-foryou").hidden = name !== "foryou";
  if (name === "plan") document.dispatchEvent(new CustomEvent("panelshown", { detail: "trip" }));       // the map needs a resize after being hidden
  if (name === "itins" && !IT.loaded) loadItins().catch((e) => $("#itin-list").replaceChildren(errorCard(e instanceof ApiError ? e : new ApiError(e.message, -1), () => loadItins())));
  if (name === "foryou" && TRIPS.refreshForYou) TRIPS.refreshForYou();
}

async function showShared(token) {
  SHOW_PANEL("trip");
  IT.loaded = true;
  showTripTab("itins");
  const box = $("#itin-list");
  box.replaceChildren(h("p", { class: "small" }, "Opening the shared itinerary…"));
  try {
    const t = await api("/api/trips/shared", { token });
    box.replaceChildren(h("article", { class: "card itin" }, h("div", { class: "itin-head" }, h("div", null, h("span", { class: "eyebrow" }, "SHARED WITH YOU"), h("h3", null, t.title), h("p", { class: "small" }, dates(t)))),
      tripView(t, { readonly: true, actions: [
        h("button", { type: "button", class: "primary", onclick: async () => {
          const c = await tapi("create", { title: t.title + " (copy)", description: t.description, start_date: t.start_date, end_date: t.end_date, stops: t.stops.map((x) => ({ place: x.place, day: x.day, notes: x.notes })) });
          IT.open.add(c.id); history.replaceState(null, "", "#trip"); await loadItins();
        } }, "Copy to my itineraries"),
        h("button", { type: "button", class: "ghost", onclick: () => { TRIPS.showRoute(t.route.geometry, t.route.waypoints); showTripTab("plan"); } }, "Show on map")] })));
  } catch (err) {
    box.replaceChildren(notice("red", "", "This link does not work", err.status === 404 ? "The itinerary was deleted or is no longer shared." : err.message));
  }
}

function initItineraries() {
  document.querySelectorAll("#trips-tabs [data-tt]").forEach((b) => b.addEventListener("click", () => showTripTab(b.dataset.tt)));
  $("#itin-new").addEventListener("click", () => openEditor(null));
  initForYou();
  if (SHARED_TOKEN) showShared(SHARED_TOKEN);
}
