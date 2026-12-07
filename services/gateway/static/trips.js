"use strict";

/* ------------------------------------------------------------------ Trips: the whole of Cameroon
 * Uses helpers from app.js (h, s, $, api, run, card, facts, hood, notice, dialog, dur, routeView, planView, departureView).
 */

/* Hooks that itineraries.js uses to drive the route planner and its map (filled in by initTrip). */
const TRIPS = { showRoute: () => {}, setPoint: () => {}, refreshForYou: null };

/* A small SVG map of a journey, for chat answers and as a fallback when WebGL is not available. */
function lineMap(geometry, waypoints) {
  const pts = geometry && geometry.length ? geometry : (waypoints || []).map((w) => [w.lon, w.lat]);
  const lons = pts.map((p) => p[0]), lats = pts.map((p) => p[1]);
  const lon0 = Math.min(...lons), lon1 = Math.max(...lons), lat0 = Math.min(...lats), lat1 = Math.max(...lats);
  const k = Math.cos((((lat0 + lat1) / 2) * Math.PI) / 180);
  const w = Math.max((lon1 - lon0) * k, 0.02), hgt = Math.max(lat1 - lat0, 0.02), W = 520, pad = 28;
  const sc = (W - 2 * pad) / Math.max(w, hgt * 0.9);
  const H = Math.min(420, Math.max(160, hgt * sc + 2 * pad));
  const X = (lo) => pad + (lo - lon0) * k * sc, Y = (la) => H - pad - (la - lat0) * sc;
  const svg = s("svg", { class: "map", viewBox: `0 0 ${W} ${Math.round(H)}`, role: "img", "aria-label": "Journey line" });
  svg.append(s("polyline", { class: "route", points: pts.map(([lo, la]) => `${X(lo).toFixed(1)},${Y(la).toFixed(1)}`).join(" ") }));
  (waypoints || []).forEach((p) => {
    svg.append(s("circle", { class: p.kind === "town" ? "node" : "stop", cx: X(p.lon), cy: Y(p.lat), r: p.kind === "town" ? 3.5 : 7 }));
    if (p.num != null) svg.append(s("text", { class: "stopnum", x: X(p.lon), y: Y(p.lat) + 3.5 }, String(p.num)));
    svg.append(s("text", { class: "on", x: X(p.lon) + 10, y: Y(p.lat) + 4 }, p.name));
  });
  return svg;
}

/* Search box over every place in Cameroon. Returns {get(), set(entry)}; `onchange` fires when the user picks something. */
function combo(root, { placeholder = "Search a place…", label = "Place", onchange, filter = {} } = {}) {
  const input = h("input", { type: "text", role: "combobox", "aria-expanded": "false", "aria-autocomplete": "list", "aria-label": label,
    placeholder, autocomplete: "off" });
  const list = h("ul", { class: "combo-list", role: "listbox", hidden: true });
  root.replaceChildren(input, list);
  let picked = null, timer = 0, seq = 0, items = [], active = -1, inflight = Promise.resolve();
  const close = () => { list.hidden = true; input.setAttribute("aria-expanded", "false"); active = -1; };
  const choose = (e) => { seq++; clearTimeout(timer); picked = e; input.value = e.name + (e.type !== "city" ? " · " + e.city_name : ""); close(); if (onchange) onchange(e); };
  const draw = () => {
    list.replaceChildren(...items.map((e, i) => h("li", { role: "option", "aria-selected": String(i === active), onmousedown: (ev) => { ev.preventDefault(); choose(e); } },
      h("span", null, e.name), h("small", null, `${e.type === "city" ? (e.category === "capital" ? "Regional capital" : "Town") : e.category.replace(/_/g, " ")} · ${e.city_name}`))));
    list.hidden = !items.length;
    input.setAttribute("aria-expanded", String(!!items.length));
  };
  const search = () => {
    const mine = ++seq;
    inflight = (async () => {
      try {
        const r = await api("/api/trip/places/search", { q: input.value.replace(/ · .*$/, ""), limit: 9, ...filter });
        if (mine !== seq) return;                       // a newer search, or a choice, made this answer obsolete
        items = r.results; active = -1; draw();
      } catch (e) { /* the page shows connection problems elsewhere */ }
    })();
    return inflight;
  };
  input.addEventListener("input", () => { picked = null; clearTimeout(timer); timer = setTimeout(() => { timer = 0; search(); }, 150); });
  input.addEventListener("focus", () => { input.select(); search(); });
  input.addEventListener("blur", () => setTimeout(() => { seq++; close(); }, 120));
  input.addEventListener("keydown", async (ev) => {
    if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      ev.preventDefault();
      if (list.hidden) { search(); return; }
      active = (active + (ev.key === "ArrowDown" ? 1 : -1) + items.length) % items.length; draw();
    } else if (ev.key === "Enter" && !list.hidden) {
      ev.preventDefault();
      if (timer) { clearTimeout(timer); timer = 0; await search(); }      // typed just now: wait for suggestions that match the text
      else await inflight;
      if (items.length) choose(items[active < 0 ? 0 : active]);
    } else if (ev.key === "Escape") close();
  });
  return { get: () => picked, set: (e) => { picked = e; input.value = e ? e.name + (e.type !== "city" ? " · " + e.city_name : "") : ""; }, input };
}

function placeDialog(id, { onFrom, onTo }) {
  api("/api/trip/places/get", { id }).then((p) => {
    p = { ...p, lon: p.lng, type: "place" };
    const img = p.image && /^https?:/.test(p.image) ? h("img", { class: "place-img", src: p.image, alt: p.name, loading: "lazy", referrerpolicy: "no-referrer", onerror: (e) => e.target.remove() }) : null;
    dialog(img, h("h3", null, p.name), h("p", { class: "small" }, `${p.category_label} · ${p.quartier || p.city_name}, ${p.city_name}`),
      p.description ? h("p", null, p.description) : h("p", { class: "small" }, "Name and position come from OpenStreetMap; no description is available."),
      p.history ? h("p", { class: "small" }, p.history) : null,
      (p.tags || []).length ? h("div", { class: "chips" }, p.tags.map((t) => h("span", { class: "chip" }, t))) : null,
      facts([p.avg_price_fcfa != null ? ["Typical price", p.avg_price_fcfa ? `${p.avg_price_fcfa.toLocaleString("en")} FCFA` : "Free"] : null, p.best_time ? ["Best time", p.best_time] : null,
        p.popularity != null ? ["Popularity", `${p.popularity}/100`] : null, p.founded_year ? ["Since", p.founded_year] : null].filter(Boolean)),
      h("div", { class: "btns" },
        h("button", { type: "button", class: "primary", onclick: () => { $("#dlg").close(); onTo(p); } }, "Go here"),
        h("button", { type: "button", class: "ghost", onclick: () => { $("#dlg").close(); addToItinerary(p); } }, "Add to itinerary"),
        h("button", { type: "button", class: "ghost", onclick: () => { $("#dlg").close(); onFrom(p); } }, "Start here"),
        p.maps_url ? h("a", { class: "ghost linkbtn", href: p.maps_url, target: "_blank", rel: "noopener" }, "Open in Maps ↗") : null));
  }).catch((e) => dialog(h("p", { class: "error" }, e.message)));
}

function initTrip() {
  const N = META.national;
  const xs = { city: "yaounde", cat: "", q: "" };
  const from = combo($("#trip-from"), { label: "From", placeholder: "From: town, neighbourhood or place" });
  const to = combo($("#trip-to"), { label: "To", placeholder: "To: town, neighbourhood or place" });
  const cityEntry = (id) => { const c = N.cities.find((x) => x.id === id); return { id: "city:" + c.id, name: c.name, type: "city", city: c.id, city_name: c.name, lat: c.lat, lon: c.lon, category: c.kind }; };
  from.set(cityEntry("yaounde"));
  to.set(cityEntry("douala"));
  const hour = $("#trip-hour"), hv = $("#trip-hour-val");
  const upd = () => (hv.textContent = fmtHour(Number(hour.value)));
  hour.addEventListener("input", upd); upd();
  const box = $("#trip-result"), form = $("#trip-form"), mapBox = $("#trip-map");
  const common = () => ({ hour: Number(hour.value), rain: $("#trip-rain").checked, weekend: $("#trip-weekend").checked });
  const need = () => { if (!from.get() || !to.get()) throw new ApiError("Pick a starting point and a destination from the suggestions.", -1); };

  // stops
  const stops = [];
  const stopsBox = $("#trip-stops");
  const drawStops = () => stopsBox.replaceChildren(...stops.map((e, i) => h("span", { class: "chip", "aria-pressed": "true" }, `${i + 1}. ${e.name}`,
    h("button", { type: "button", "aria-label": "Remove " + e.name, class: "x", onclick: () => { stops.splice(i, 1); drawStops(); } }, "×"))));
  const stopPick = combo($("#trip-stop-pick"), { label: "Add a stop", placeholder: "Add a stop…", onchange: (e) => { if (!stops.some((x) => x.id === e.id)) stops.push(e); stopPick.set(null); drawStops(); } });
  $("#trip-addstop").addEventListener("click", () => ($("#trip-stops-wrap").hidden = !$("#trip-stops-wrap").hidden));

  // map
  let geo = null, view = "country", scene = null, network = null, tileError = false;
  let placesOnMap = false, mapPlaces = [], mapPlacesSeq = 0, locationWatch = null;
  const placeToggle = $("#map-places"), placeCategory = $("#map-place-category");
  const placeStatus = $("#map-place-status"), locationStatus = $("#map-location-status"), locationButton = $("#map-locate");
  const placeColors = { hotel: "#2463a2", restaurant: "#ad3545", cafe: "#805812", museum: "#7b4ea3", nature: "#27845a", market: "#d07424" };
  const hubs = N.cities.map((c) => ({ id: "city:" + c.id, lon: c.lon, lat: c.lat, kind: "city", covered: c.kind === "capital", label: c.kind === "capital" ? c.name : "", name: c.name }));
  const sceneFor = () => {
    const edges = network ? network.roads.map((r) => r.geometry) : null;
    if (scene) {
      const ids = new Set(scene.waypoints.map((w) => w.name));
      const markers = scene.waypoints.map((w) => ({ lon: w.lon, lat: w.lat, kind: w.kind === "stop" ? "stop" : "city", num: w.num, covered: w.kind === "start", label: w.name, active: true }));
      hubs.forEach((c) => { if (!ids.has(c.name) && c.label) markers.push({ ...c }); });
      if (placesOnMap) mapPlaces.forEach((p) => markers.push({ id: p.id, lon: p.lon, lat: p.lat, kind: "place", label: p.name, category: p.category, color: placeColors[p.category] }));
      return { markers, route: scene.geometry, edges, focus: "route" };
    }
    const a = from.get(), b = to.get();
    const markers = hubs.map((c) => ({ ...c, active: (a && a.city === c.id.slice(5)) || (b && b.city === c.id.slice(5)) }));
    [a, b].forEach((e) => { if (e && e.type !== "city") markers.push({ id: e.id, lon: e.lon, lat: e.lat, kind: "node", label: e.name, active: true }); });
    if (placesOnMap) mapPlaces.forEach((p) => markers.push({ id: p.id, lon: p.lon, lat: p.lat, kind: "place", label: p.name, category: p.category, color: placeColors[p.category] }));
    return { markers, edges, focus: placesOnMap ? "places" : "country" };
  };
  const updateNote = () => {
    $("#map-note").textContent = tileError ? "Map tiles could not be loaded. Markers and routes are still shown."
      : scene ? "Route follows OpenStreetMap roads between towns; dashed or straight parts are estimates." : "Cameroon road network · pick two places";
  };
  const setPlaceStatus = (text, error = false) => {
    placeStatus.textContent = text;
    placeStatus.hidden = !text;
    placeStatus.classList.toggle("error", error);
  };
  const loadMapPlaces = async () => {
    const request = ++mapPlacesSeq;
    if (!placesOnMap) return;
    setPlaceStatus("Loading places…");
    try {
      const r = await api("/api/trip/places/search", {
        city: xs.city, category: xs.cat || undefined, types: ["place"], limit: 40,
      });
      if (request !== mapPlacesSeq) return;
      mapPlaces = r.results;
      const available = N.place_counts[xs.city] || {};
      const total = xs.cat ? (available[xs.cat] || 0) : Object.values(available).reduce((sum, n) => sum + n, 0);
      const cityName = N.cities.find((c) => c.id === xs.city).name;
      setPlaceStatus(`Showing ${mapPlaces.length} of ${total} places in ${cityName}.`);
      drawMap();
    } catch (e) {
      if (request !== mapPlacesSeq) return;
      mapPlaces = [];
      setPlaceStatus("Could not load map places: " + e.message, true);
      drawMap();
    }
  };
  const drawMap = () => {
    if (!geo) return;
    document.querySelectorAll("[data-view]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.view === view)));
    updateNote();
    if (!geo.failed) {
      geo.setScene(sceneFor());
      if (view === "city" && !scene && !placesOnMap && to.get()) geo.focusOn(to.get().lon, to.get().lat, 12.5);
      return;
    }
    mapBox.replaceChildren(scene ? lineMap(scene.geometry, scene.waypoints) : countryMap(from.get() && from.get().city === "yaounde" ? "bastos" : "city:" + (from.get() || {}).city, to.get() && to.get().city === "yaounde" ? "bastos" : "city:" + (to.get() || {}).city));
  };
  const setPoint = (which, e) => { (which === "from" ? from : to).set(e); scene = null; drawMap(); };
  TRIPS.setPoint = setPoint;
  TRIPS.showRoute = (geometry, waypoints) => { scene = { geometry, waypoints }; drawMap(); };
  const showMap = () => {
    if (geo) { if (!geo.failed) geo.resize(); return; }
    mapBox.classList.add("geomap");
    geo = new GeoMap(mapBox, {
      onPick: (id, shift) => {
        const c = N.cities.find((x) => "city:" + x.id === id);
        if (c) setPoint(shift ? "from" : "to", cityEntry(c.id));
        else placeDialog(id, {
          onFrom: (e) => setPoint("from", e),
          onTo: (e) => setPoint("to", e),
        });
      },
      onStatus: (st) => { tileError = st === "error"; updateNote(); },
    });
    if (geo.failed) { document.querySelector(".mapctl").hidden = true; mapBox.classList.remove("geomap"); }
    drawMap();
    api("/api/trip/network").then((n) => { network = n; drawMap(); }).catch(() => {});
  };
  document.addEventListener("panelshown", (e) => { if (e.detail === "trip") showMap(); });
  if (!$("#panel-trip").hidden) showMap();
  document.querySelectorAll("[data-view]").forEach((b) => b.addEventListener("click", () => {
    view = b.dataset.view;
    drawMap();
    if (view === "country" && !scene && geo && !geo.failed) geo.focusOn(null);
  }));
  document.querySelectorAll("[data-style]").forEach((b) => b.addEventListener("click", () => {
    if (!geo || geo.failed) return;
    const t = to.get() || cityEntry("yaounde");
    geo.setMode(b.dataset.style, { lon: t.lon, lat: t.lat });
    $("#map-relief-wrap").hidden = b.dataset.style !== "3d";
    document.querySelectorAll("[data-style]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  }));
  $("#map-relief").addEventListener("change", (e) => geo && !geo.failed && geo.setRelief(e.target.checked));
  placeCategory.replaceChildren(h("option", { value: "" }, "All categories"),
    ...N.categories.map((c) => h("option", { value: c.id }, c.label)));
  placeCategory.addEventListener("change", () => {
    xs.cat = placeCategory.value;
    drawCats();
    loadList();
    if (placesOnMap) loadMapPlaces();
  });
  placeToggle.addEventListener("change", () => {
    placesOnMap = placeToggle.checked;
    mapPlacesSeq++;
    if (placesOnMap) loadMapPlaces();
    else { mapPlaces = []; setPlaceStatus(""); drawMap(); }
  });
  const stopLocationWatch = (message) => {
    if (locationWatch !== null && navigator.geolocation) navigator.geolocation.clearWatch(locationWatch);
    locationWatch = null;
    if (geo && !geo.failed) geo.setUserLocation(null, null);
    locationButton.textContent = "Track my location";
    locationButton.setAttribute("aria-pressed", "false");
    if (message) {
      locationStatus.textContent = message;
      locationStatus.hidden = false;
      locationStatus.classList.add("error");
    }
  };
  locationButton.addEventListener("click", () => {
    if (locationWatch !== null) {
      stopLocationWatch("Location tracking stopped. Your location is not saved or sent to the server.");
      return;
    }
    if (!navigator.geolocation) {
      stopLocationWatch("Location is unavailable in this browser.");
      return;
    }
    locationButton.textContent = "Stop tracking";
    locationButton.setAttribute("aria-pressed", "true");
    locationStatus.textContent = "Waiting for location permission… Your location stays on this device.";
    locationStatus.hidden = false;
    locationStatus.classList.remove("error");
    let firstFix = true;
    locationWatch = navigator.geolocation.watchPosition((position) => {
      const { latitude: lat, longitude: lon, accuracy } = position.coords;
      if (geo && !geo.failed) {
        geo.setUserLocation(lat, lon, accuracy);
        if (firstFix) geo.focusOn(lon, lat, 15);
      }
      firstFix = false;
      locationStatus.textContent = `Live location on this device · accuracy about ${Math.round(accuracy)} m.`;
      locationStatus.hidden = false;
      locationStatus.classList.remove("error");
    }, (error) => {
      const message = error.code === 1 ? "Location permission was denied. Allow it in your browser settings to use this feature."
        : error.code === 2 ? "Your device could not determine a location."
          : "Location took too long. Try again when GPS or network positioning is available.";
      stopLocationWatch(message);
    }, { enableHighAccuracy: true, maximumAge: 10000, timeout: 20000 });
  });
  document.addEventListener("panelshown", (e) => {
    if (e.detail !== "trip" && locationWatch !== null) {
      stopLocationWatch("Location tracking stopped when you left Trips.");
      if (geo && !geo.failed) geo.setUserLocation(null, null);
    }
  });
  document.querySelectorAll("[data-mode]").forEach((b) => b.addEventListener("click", () => {
    $("#trip-mode").value = b.dataset.mode;
    document.querySelectorAll("[data-mode]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  }));
  [from.input, to.input].forEach((i) => i.addEventListener("input", () => { if (scene) { scene = null; drawMap(); } }));

  const show = (r) => { scene = { geometry: r.geometry, waypoints: r.waypoints }; drawMap(); };
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    run(form, box, async () => {
      need();
      const r = await api("/api/trip/journey", { from: from.get().id, to: to.get().id, mode: $("#trip-mode").value, ...common() });
      box.replaceChildren(card(...routeView(r)));
      show(r);
    });
  });
  $("#trip-plan-btn").addEventListener("click", () => run(form, box, async () => {
    if (!from.get()) throw new ApiError("Pick a starting point first.", -1);
    if (!stops.length) throw new ApiError("Add at least one stop.", -1);
    const p = await api("/api/trip/journey/plan", { start: from.get().id, stops: stops.map((x) => x.id), round_trip: $("#trip-round").checked, ...common() });
    box.replaceChildren(card(...planView(p)));
    show(p);
  }));
  $("#trip-departure-btn").addEventListener("click", () => run(form, box, async () => {
    need();
    const c = common();
    const d = await api("/api/trip/journey/departure", { from: from.get().id, to: to.get().id, rain: c.rain, weekend: c.weekend });
    box.replaceChildren(card(...departureView(d)));
  }));
  $("#trip-hospital").addEventListener("click", () => run(form, box, async () => {
    if (!from.get()) throw new ApiError("Pick where you are first.", -1);
    const r = await api("/api/trip/journey/nearest", { from: from.get().id, ...common() });
    box.replaceChildren(card(h("p", { class: "eyebrow" }, "NEAREST HEALTH FACILITY"), ...routeView(r),
      r.alternatives && r.alternatives.length > 1 ? h("p", { class: "small" }, "Other options: " + r.alternatives.slice(1, 4).map((a) => `${a.name} (${dur(a.minutes)})`).join(", ")) : null,
      h("p", { class: "small" }, "If it is urgent, do not wait: contact local emergency services.")));
    show(r);
  }));

  // explore
  const cats = N.categories, counts = N.place_counts;
  const xcity = combo($("#explore-city"), { label: "Town", placeholder: "Town", filter: { types: ["city"] }, onchange: (e) => { xs.city = e.city; drawCats(); loadList(); if (placesOnMap) loadMapPlaces(); } });
  xcity.set(cityEntry("yaounde"));
  const drawCats = () => {
    const have = counts[xs.city] || {};
    const items = [["", "All"], ...cats.filter((c) => have[c.id]).map((c) => [c.id, c.label])];
    placeCategory.value = xs.cat;
    $("#explore-cats").replaceChildren(...items.map(([id, name]) => h("button", { type: "button", "aria-pressed": String(xs.cat === id), onclick: () => { xs.cat = id; drawCats(); loadList(); if (placesOnMap) loadMapPlaces(); } },
      name, h("span", null, id ? have[id] : Object.values(have).reduce((a, b) => a + b, 0)))));
  };
  let xseq = 0;
  const loadList = async () => {
    const mine = ++xseq, list = $("#explore-list");
    try {
      const r = await api("/api/trip/places/search", { q: xs.q, city: xs.city, category: xs.cat || undefined, types: ["place"], limit: 24 });
      if (mine !== xseq) return;
      list.replaceChildren(...(r.results.length ? r.results.map((p) => h("button", { type: "button", class: "place-card", onclick: () => placeDialog(p.id, { onFrom: (e) => setPoint("from", e), onTo: (e) => { setPoint("to", e); window.scrollTo({ top: 0, behavior: "smooth" }); } }) },
        h("b", null, p.name), h("small", null, `${p.category.replace(/_/g, " ")}${p.quartier && p.quartier !== p.city_name ? " · " + p.quartier : ""}`)))
        : [h("p", { class: "empty" }, "No place found in this town for that search.")]));
    } catch (e) { $("#explore-list").replaceChildren(h("p", { class: "error" }, e.message)); }
  };
  let qt = 0;
  $("#explore-q").addEventListener("input", (e) => { xs.q = e.target.value.trim(); clearTimeout(qt); qt = setTimeout(loadList, 200); });
  drawCats(); loadList();
}
