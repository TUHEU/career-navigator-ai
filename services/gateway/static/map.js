"use strict";

/*
 * GeoMap: a real map for the Trips panel, built on MapLibre GL (vendored in /static/vendor).
 *   map        OpenStreetMap standard tiles
 *   3d         OpenStreetMap data as vector tiles (OpenFreeMap) with extruded buildings, plus terrain relief
 *   satellite  Esri World Imagery
 * Markers are HTML elements so they survive a style change; the route and road-sample lines are re-added after each style load.
 */
(function () {
  const OSM_ATTR = '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors';
  const raster = (id, tiles, attribution, maxzoom = 19) => ({
    version: 8,
    sources: { [id]: { type: "raster", tiles, tileSize: 256, maxzoom, attribution } },
    layers: [{ id, type: "raster", source: id }],
  });
  const STYLES = {
    map: () => raster("osm", ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], OSM_ATTR),
    satellite: () => raster("sat", ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"],
      "Imagery © Esri, Maxar, Earthstar Geographics", 18),
    "3d": () => "https://tiles.openfreemap.org/styles/liberty",
  };
  const DEM = {
    type: "raster-dem",
    tiles: ["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"],
    encoding: "terrarium", tileSize: 256, maxzoom: 14,
    attribution: "Terrain © Mapzen, AWS Open Data",
  };
  const COUNTRY = [[8.3, 1.6], [16.3, 13.2]];

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  class GeoMap {
    constructor(container, opts = {}) {
      this.opts = opts;
      this.mode = "map";
      this.scene = { markers: [], route: null, leg: null, edges: null, focus: "country" };
      this.markers = [];
      this.userMarker = null;
      this.ready = false;
      this.failed = false;
      if (typeof maplibregl === "undefined") { this.failed = true; return; }
      try {
        this.map = new maplibregl.Map({
          container, style: STYLES.map(), bounds: COUNTRY, fitBoundsOptions: { padding: 24 },
          attributionControl: { compact: true }, maxPitch: 75, cooperativeGestures: false,
        });
      } catch (err) { this.failed = true; return; }
      this.map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
      window.__gm = this.map;
      this.map.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-left");
      this.map.on("style.load", () => { this.ready = true; this.decorate(); });
      this.map.on("error", (e) => {
        const msg = String((e && e.error && e.error.message) || "");
        if (/fetch|network|failed|load/i.test(msg) && !this.reported) { this.reported = true; if (opts.onStatus) opts.onStatus("error"); }
      });
    }

    setMode(mode, target) {
      if (this.failed || mode === this.mode) return;
      this.mode = mode;
      this.reported = false;
      if (this.opts.onStatus) this.opts.onStatus("ok");
      this.ready = false;
      this.map.setStyle(STYLES[mode](), { diff: false });
      // 3D only makes sense close up (buildings appear from zoom 14, relief from ~8): zoom in on the chosen city.
      const move = { pitch: mode === "3d" ? 62 : 0, bearing: mode === "3d" ? -18 : 0, duration: 1200 };
      if (mode === "3d" && target && this.map.getZoom() < 10) { move.center = [target.lon, target.lat]; move.zoom = 12.8; }
      this.map.easeTo(move);
    }

    resize() { if (!this.failed) this.map.resize(); }

    focusOn(lon, lat, zoom = 12) {
      if (this.failed) return;
      if (lon == null) { this.map.fitBounds(COUNTRY, { padding: 24, duration: 700, bearing: this.map.getBearing(), pitch: this.map.getPitch() }); return; }
      this.map.flyTo({ center: [lon, lat], zoom, duration: 900 });
    }

    /* scene: { markers: [{lon, lat, label, kind, covered, num, active, id}], route: [[lon,lat]], leg: [[lon,lat],[lon,lat]],
                edges: [[[lon,lat],[lon,lat]]], focus: "country" | "city" | "route" } */
    setScene(scene) {
      this.scene = { markers: [], route: null, leg: null, edges: null, focus: "country", ...scene };
      if (this.failed) return;
      this.drawMarkers();
      if (this.ready) this.decorate();
      this.fit();
    }

    fit() {
      const { focus, route, markers, leg } = this.scene;
      let pts = null;
      if (focus === "route" && route && route.length > 1) pts = route;
      else if (focus === "city" || focus === "places") pts = markers.filter((m) => m.kind !== "city").map((m) => [m.lon, m.lat]);
      else if (leg) pts = leg;
      if (!pts || pts.length < 2) { this.map.fitBounds(COUNTRY, { padding: 24, duration: 600, bearing: this.map.getBearing(), pitch: this.map.getPitch() }); return; }
      const b = new maplibregl.LngLatBounds(pts[0], pts[0]);
      pts.forEach((p) => b.extend(p));
      this.map.fitBounds(b, { padding: focus === "places" ? 64 : focus === "city" ? 50 : 70, duration: 700, maxZoom: focus === "route" ? 15 : focus === "places" ? 14 : 8,
        bearing: this.map.getBearing(), pitch: this.map.getPitch() });
    }

    drawMarkers() {
      this.markers.forEach((m) => m.remove());
      this.markers = this.scene.markers.map((m) => {
        const node = el("div", `gm-marker gm-${m.kind}${m.covered ? " covered" : ""}${m.active ? " active" : ""}`);
        node.append(el("i", "gm-dot", m.num != null ? String(m.num) : null));
        if (m.label) node.append(el("span", "gm-label", m.label));
        node.title = m.label || "";
        if (m.category) node.style.setProperty("--place-color", m.color || "");
        if (m.id && this.opts.onPick) {
          node.setAttribute("role", "button");
          node.setAttribute("tabindex", "0");
          node.setAttribute("aria-label", m.label || "Select map marker");
          const pick = (ev) => { ev.stopPropagation(); this.opts.onPick(m.id, ev.shiftKey); };
          node.addEventListener("click", pick);
          node.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); pick(ev); } });
          node.classList.add("pick");
        }
        return new maplibregl.Marker({ element: node, anchor: "center" }).setLngLat([m.lon, m.lat]).addTo(this.map);
      });
    }

    setUserLocation(lat, lon, accuracy) {
      if (this.failed) return;
      if (lat == null || lon == null) {
        if (this.userMarker) this.userMarker.remove();
        this.userMarker = null;
        return;
      }
      if (!this.userMarker) {
        const node = el("div", "gm-marker gm-user");
        node.setAttribute("aria-hidden", "true");
        node.append(el("i", "gm-dot"));
        this.userMarker = new maplibregl.Marker({ element: node, anchor: "center" }).setLngLat([lon, lat]).addTo(this.map);
      } else {
        this.userMarker.setLngLat([lon, lat]);
      }
      this.userMarker.getElement().title = `Your location · accuracy about ${Math.round(accuracy || 0)} m`;
    }

    setRelief(on) {
      this.relief = !!on;
      if (!this.failed && this.ready) this.decorate();
    }

    /* Add (or refresh) the route/leg/edge layers. Safe to call after every style load. */
    decorate() {
      const map = this.map;
      if (this.mode === "3d" && this.relief) {
        if (!map.getSource("dem")) map.addSource("dem", DEM);
        map.setTerrain({ source: "dem", exaggeration: 1.4 });
      } else if (map.getTerrain && map.getTerrain()) map.setTerrain(null);
      const line = (id, coords, paint, extra = {}) => {
        const data = { type: "Feature", properties: {}, geometry: coords };
        if (map.getSource(id)) map.getSource(id).setData(data);
        else {
          map.addSource(id, { type: "geojson", data });
          map.addLayer({ id, type: "line", source: id, layout: { "line-cap": "round", "line-join": "round" }, paint, ...extra });
        }
      };
      const empty = { type: "LineString", coordinates: [] };
      const { edges, route, leg } = this.scene;
      const sat = this.mode === "satellite";
      line("edges", edges ? { type: "MultiLineString", coordinates: edges } : { type: "MultiLineString", coordinates: [] },
        { "line-color": sat ? "#ffffff" : "#2463a2", "line-width": 2, "line-opacity": 0.45 });
      line("leg", leg ? { type: "LineString", coordinates: leg } : empty,
        { "line-color": sat ? "#ffd166" : "#ad3545", "line-width": 3, "line-dasharray": [2, 2] });
      line("route-casing", route ? { type: "LineString", coordinates: route } : empty, { "line-color": "#ffffff", "line-width": 9, "line-opacity": 0.9 });
      line("route", route ? { type: "LineString", coordinates: route } : empty, { "line-color": "#2463a2", "line-width": 5 });
    }
  }

  window.GeoMap = GeoMap;
})();
