// Zoom-loaded centrality viewer. Data come only from ./data (same origin).
// All text from the data is inserted with textContent, never as HTML.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const el = (tag, text) => { const e = document.createElement(tag); if (text != null) e.textContent = text; return e; };

  // one site, one data folder per city (data/cities.json lists them); #city=ID&mode=NAME in the URL
  const hashParams = () => new URLSearchParams(location.hash.slice(1));
  const getJSON = (url) => fetch(url).then((r) => { if (!r.ok) throw new Error(url + ": " + r.status); return r.json(); });
  getJSON("data/cities.json").then((cj) => {
    const cities = (cj.cities || []).filter((c) => /^[A-Za-z0-9_-]+$/.test(String(c.id)));
    if (!cities.length) throw new Error("no cities in data/cities.json");
    const ids = cities.map((c) => String(c.id));
    const want = hashParams().get("city");
    const city = ids.includes(want) ? want : ids[0];
    const base = "data/" + city + "/";
    return getJSON(base + "meta.json").then((meta) => init(meta, base, cities, city));
  }).catch((err) => {
    $("title").textContent = "Could not load data (open this page through a web server).";
    console.error(err);
  });
  window.addEventListener("hashchange", () => {
    const now = hashParams().get("city");
    if (now && now !== window.__city) location.reload();
  });

  function init(meta, base, cities, city) {
    window.__city = city;
    document.title = meta.title;
    let dark = false, bufferColor = "#bdb5a5", hlColor = "#5b3fa0";
    const names = Object.keys(meta.themes);
    const askedMode = hashParams().get("mode");
    let userMode = names.includes(askedMode);          // a mode picked by the person travels with them
    let current = userMode ? askedMode : (names.includes(meta.default_theme) ? meta.default_theme : names[0]);
    const writeHash = () => {
      const h = new URLSearchParams(); h.set("city", city); if (userMode) h.set("mode", current);
      history.replaceState(null, "", "#" + h.toString());
    };
    // city switch: shown only when the site holds more than one city
    const csel = $("city");
    if (cities.length > 1) {
      cities.forEach((c) => { const o = el("option", String(c.name || c.id).toLocaleUpperCase("es")); o.value = String(c.id); csel.appendChild(o); });
      csel.value = city;
      csel.addEventListener("change", (ev) => {
        const h = new URLSearchParams(); h.set("city", ev.target.value); if (userMode) h.set("mode", current);
        location.hash = h.toString();            // the hashchange listener reloads with the new city
      });
    } else {
      $("city-row").style.display = "none";
    }
    // boundary labels: "Metro boundary" + buffer for SPS; one limit, no buffer, for Tegucigalpa
    $("lyr-metro-label").lastChild.textContent = " " + (meta.boundary_label || "Metro boundary");
    if (meta.has_buffer === false) {
      $("lyr-buffer-label").style.display = "none";
      $("legend-note").textContent = "Quantile classes on a log scale. Grey: streets crossing the limit (computed, not reported).";
    } else {
      $("lyr-buffer-label").lastChild.textContent = " " + (meta.buffer_label || "Buffer");
    }
    $("title").textContent = meta.title;
    $("subtitle").textContent = meta.subtitle;
    $("about").textContent = meta.about;
    $("credits").textContent = meta.credits;
    $("zoom-note").textContent = "All streets load from zoom " + meta.min_zoom + "; before that, the main corridors.";

    buildCite(meta);
    buildSignature(meta);
    if (!meta.has_restricted) $("opt-restricted").disabled = true;

    const map = L.map("map", { preferCanvas: true, zoomControl: true });
    // open centred on the city centre (meta.start), zoomed to radius_km around it (default 5 km),
    // or meta.start.zoom if the config sets one; without a centre, the whole area as before
    if (meta.start && meta.start.center) {
      const st = meta.start;
      const z = st.zoom != null ? st.zoom
        : st.radius_km ? map.getBoundsZoom(L.latLng(st.center).toBounds(st.radius_km * 2000))   // the city core
        : map.getBoundsZoom(meta.bounds);                                                       // the whole area
      map.setView(st.center, z);
    } else {
      map.fitBounds(meta.bounds);
    }
    // button under the zoom control: back to the whole area
    const Whole = L.Control.extend({
      options: { position: "topleft" },
      onAdd: function () {
        const box = L.DomUtil.create("div", "leaflet-bar");
        const a = L.DomUtil.create("a", "whole-area", box);
        a.href = "#"; a.setAttribute("role", "button");
        a.title = "Show the whole area"; a.setAttribute("aria-label", "Show the whole area");
        a.textContent = "\u2922";
        L.DomEvent.disableClickPropagation(box);
        L.DomEvent.on(a, "click", (ev) => { L.DomEvent.preventDefault(ev); map.fitBounds(meta.bounds); });
        return box;
      },
    });
    map.addControl(new Whole());
    const bm = meta.basemap || {};
    const tileUrl = (d) => (d && bm.dark_url) ? bm.dark_url : bm.url;
    const tiles = bm.url ? L.tileLayer(tileUrl(false), {
      maxZoom: bm.max_zoom || 19, subdomains: bm.subdomains || "abc",
      attribution: bm.attribution, referrerPolicy: "strict-origin-when-cross-origin",
    }).addTo(map) : null;
    if (!tiles) map.attributionControl.addAttribution("&copy; OpenStreetMap contributors");

    const renderer = L.canvas({ padding: 0.3 });
    let highlight = "none";
    let minClass = 0;            // classes below this (0-based) are hidden

    function style(f) {
      const p = f.properties;
      if (p.cl < minClass) return { opacity: 0, weight: 0 };
      const hl = (highlight === "unnamed" && !p.n && !p.r) || (highlight === "restricted" && p.ra === 1) || (highlight === "bridges" && p.br === 1);
      if (hl) return { color: hlColor, weight: 2.2, opacity: 0.95 };
      if (!p.in) return { color: bufferColor, weight: 0.6, opacity: 0.7 };
      return { color: meta.colors[p.cl] || meta.colors[0], weight: (meta.widths[p.cl] || 0.3) * 2, opacity: highlight === "none" ? 0.95 : 0.35 };
    }

    function popup(layer) {
      const p = layer.feature.properties;
      const t = el("table"); t.className = "popup-table";
      const row = (k, v) => { const tr = el("tr"); tr.appendChild(el("td", k)); tr.appendChild(el("td", v)); t.appendChild(tr); };
      row("Street", p.n || "(unnamed)");
      if (p.r) row("Ref", p.r);
      row("Class", p.c);
      row("Length", p.l.toLocaleString() + " m");
      row("Betweenness", p.b.toExponential(2));
      row("Rank", p.k.toLocaleString());
      if (!p.in) row("Note", "buffer: centrality affected by the clip");
      if (p.ra === 1) row("Access", "restricted / gate");
      if (p.br === 1) row("Structure", "bridge");
      const div = el("div"); div.appendChild(t);
      const a = el("a", "View way on OpenStreetMap");
      a.href = "https://www.openstreetmap.org/way/" + encodeURIComponent(p.o);
      a.target = "_blank"; a.rel = "noopener noreferrer";
      div.appendChild(a);
      return div;
    }

    // street name on hover (text only; the popup has the details)
    const label = (p) => p.n || p.r || "";
    // sea / lakes: own pane under every street layer, so it never covers a road
    map.createPane("sea"); map.getPane("sea").style.zIndex = 250;
    const seaCol = () => (meta.sea_colors || {})[dark ? "dark" : "light"] || (dark ? "#0e1622" : "#dfe4e2");
    const seaStyle = () => ({ stroke: false, fillColor: seaCol(), fillOpacity: 1, interactive: false });
    const sea = L.geoJSON(null, { pane: "sea", renderer: L.canvas({ pane: "sea" }), interactive: false, style: seaStyle }).addTo(map);
    if (meta.has_sea) fetch(base + "sea.geojson").then((r) => r.json()).then((g) => sea.addData(g));
    const bgStyle = () => ({ color: dark ? "#26324e" : "#d6cdb9", weight: 0.6, opacity: 1, interactive: false });
    const background = L.geoJSON(null, { renderer, interactive: false, style: bgStyle }).addTo(map);
    if (meta.has_background) fetch(base + "background.geojson").then((r) => r.json()).then((g) => { background.addData(g); background.bringToBack(); });
    const ctxStyle = () => ({ color: dark ? "#5a6585" : "#a89f8c", weight: 0.8, dashArray: "2 3", opacity: 0.9 });
    const context = L.geoJSON(null, { style: ctxStyle, onEachFeature: (f, l) => {
      if (f.properties.label) l.bindTooltip(() => el("span", f.properties.label), { sticky: true, opacity: 0.85 });
    } });
    if (meta.has_context) {
      fetch(base + "context.geojson").then((r) => r.json()).then((g) => context.addData(g));
      $("lyr-context-label").lastChild.textContent = " " + meta.context_name;
      $("lyr-context").addEventListener("change", (ev) => ev.target.checked ? context.addTo(map) : map.removeLayer(context));
    } else {
      $("lyr-context-label").style.display = "none";
    }
    // place names (towns): plain text labels, always on top
    const places = L.layerGroup().addTo(map);
    const streetLabels = L.layerGroup();
    (meta.places || []).forEach((pl) => {
      const icon = L.divIcon({ className: "place-label", html: "", iconSize: null });
      const m = L.marker([pl.lat, pl.lon], { icon, interactive: false, keyboard: false });
      m.on("add", () => { const e = m.getElement(); if (e) e.textContent = pl.name; });
      places.addLayer(m);
    });
    // main corridor names: shown from street_labels_min_zoom
    (meta.street_labels || []).forEach((sl) => {
      const icon = L.divIcon({ className: "street-label", html: "", iconSize: null });
      const m = L.marker([sl.lat, sl.lon], { icon, interactive: false, keyboard: false });
      m.on("add", () => { const e = m.getElement(); if (e) e.textContent = sl.name; });
      streetLabels.addLayer(m);
    });
    const showStreetLabels = () => {
      const on = $("lyr-places").checked && map.getZoom() >= meta.street_labels_min_zoom;
      on ? streetLabels.addTo(map) : map.removeLayer(streetLabels);
      declutterSoon();
    };
    map.on("zoomend", showStreetLabels);
    // declutter: towns first, then streets in order of centrality; a label that would overlap one
    // already shown is hidden (recomputed after every move or zoom)
    function declutter() {
      const kept = [];
      const pad = 4;
      const els = [];
      places.eachLayer((m) => { const e = m.getElement(); if (e) els.push(e); });
      if (map.hasLayer(streetLabels)) streetLabels.eachLayer((m) => { const e = m.getElement(); if (e) els.push(e); });
      els.forEach((e) => e.classList.remove("label-hidden"));
      els.forEach((e) => {
        const r = e.getBoundingClientRect();
        const hit = kept.some((k) => r.left - pad < k.right && r.right + pad > k.left && r.top - pad < k.bottom && r.bottom + pad > k.top);
        if (hit) e.classList.add("label-hidden"); else kept.push(r);
      });
    }
    const declutterSoon = () => requestAnimationFrame(declutter);
    map.on("zoomend moveend", declutterSoon);
    if (!(meta.places || []).length && !(meta.street_labels || []).length) $("lyr-places-label").style.display = "none";
    $("lyr-places").addEventListener("change", (ev) => { ev.target.checked ? places.addTo(map) : map.removeLayer(places); showStreetLabels(); });
    showStreetLabels();
    const opts = { renderer, style, onEachFeature: (f, l) => {
      l.bindPopup(() => popup(l));
      const t = label(f.properties);
      if (t) l.bindTooltip(() => el("span", t), { sticky: true, direction: "top", opacity: 0.9 });
    } };
    const overview = L.geoJSON(null, opts).addTo(map);
    const chunks = L.layerGroup().addTo(map);
    const top = L.geoJSON(null, Object.assign({}, opts, { style: () => ({ color: dark ? "#ffffff" : "#1f1410", weight: 4, opacity: 0.9 }) }));
    const bnd = {};
    const loaded = new Set();

    fetch(base + "overview.geojson").then((r) => r.json()).then((g) => overview.addData(g));
    fetch(base + "top.geojson").then((r) => r.json()).then((g) => top.addData(g));
    fetch(base + "boundaries.geojson").then((r) => r.json()).then((g) => {
      g.features.forEach((f) => {
        const kind = f.properties.kind;
        bnd[kind] = L.geoJSON(f, { interactive: false, style: { color: "#7a7266", weight: 1.5, fill: false, dashArray: kind === "buffer" ? "4 4" : null } }).addTo(map);
      });
    });

    function loadVisible() {
      if (map.getZoom() < meta.min_zoom) return;
      const b = map.getBounds();
      Object.entries(meta.cells).forEach(([name, bb]) => {
        if (loaded.has(name)) return;
        const cell = L.latLngBounds([bb[1], bb[0]], [bb[3], bb[2]]);
        if (!b.intersects(cell)) return;
        loaded.add(name);
        fetch(base + "chunks/" + encodeURIComponent(name) + ".geojson").then((r) => r.json())
          .then((g) => chunks.addLayer(L.geoJSON(g, opts)))
          .catch(() => loaded.delete(name));
      });
    }
    map.on("moveend", loadVisible);

    // intersections: circles sized by how many streets meet; hotspots get a ring
    let interMode = "off", interData = null;
    const interLayer = L.geoJSON(null, {
      pointToLayer: (f, ll) => L.circleMarker(ll, { renderer }),
      filter: (f) => interMode === "all" || (interMode === "3" && f.properties.s >= 3)
        || (interMode === "5" && f.properties.s >= 5) || (interMode === "hot" && f.properties.h === 1),
      style: (f) => interStyle(f),
      onEachFeature: (f, l) => l.bindPopup(() => {
        const p = f.properties, t = el("table"); t.className = "popup-table";
        const row = (k, v) => { const tr = el("tr"); tr.appendChild(el("td", k)); tr.appendChild(el("td", v)); t.appendChild(tr); };
        row("Streets meeting", String(p.s)); row("Legs", String(p.l)); row("Streets", p.n);
        if (p.b != null) row("Node betweenness", p.b.toExponential(2));
        if (p.h) row("Hotspot", "complex junction on main paths");
        const d = el("div"); d.appendChild(t); return d;
      }),
    });
    function interStyle(f) {
      const p = f.properties, c = meta.colors, n = c.length;
      const col = p.s >= 5 ? c[n - 1] : p.s === 4 ? c[n - 2] : p.s === 3 ? c[n - 3] : c[Math.max(n - 4, 0)];
      return { radius: 2 + Math.min(p.s, 6), color: p.h ? (dark ? "#ffffff" : "#1f1410") : col,
               weight: p.h ? 2 : 0.5, fillColor: col, fillOpacity: 0.85, opacity: 1 };
    }
    function showInter() {
      map.removeLayer(interLayer); interLayer.clearLayers();
      if (interMode === "off" || !interData) return;
      interLayer.addData(interData); interLayer.addTo(map);
    }
    if (meta.has_intersections) {
      $("inter").addEventListener("change", (ev) => {
        interMode = ev.target.value;
        if (interMode !== "off" && !interData) {
          fetch(base + "intersections.geojson").then((r) => r.json()).then((g) => { interData = g; showInter(); });
        } else { showInter(); }
      });
    } else { $("inter-label").style.display = "none"; $("inter").style.display = "none"; }

    // bridges: one point per physical bridge (same groups and types as the bridge map),
    // loaded the first time the layer is switched on; colours follow the active theme
    const bridgeRenderer = L.canvas({ padding: 0.3, tolerance: 8 });   // larger tap area on phones
    const CROSS = { w: "water", r: "a road (overpass)", o: "other (ravine, or water not in the data)" };
    // where the bridge's name comes from (bridge_names.py); unknown codes are not shown
    const NAME_FROM = { "correction": "author's correction (local knowledge)", "bridge:name": "OpenStreetMap (bridge:name)",
                        "osm_name": "OpenStreetMap", "fallback": "no bridge name in the data; street shown" };
    let bridgeData = null;
    function bridgeColors() {
      const t = meta.themes[current] || {};
      return { s: t.bridge || hlColor, soft: t.bridge_soft || t.bridge || hlColor,
               bg: t.background || (dark ? "#0b1020" : "#f3ecdd") };
    }
    function bridgeStyle(f) {
      const p = f.properties, c = bridgeColors(), r = 3 + 7 * Math.pow(Number(p.p) || 0, 1.5);
      if (p.x === "w") return { radius: r, color: c.bg, weight: 1, fillColor: c.s, fillOpacity: 1, opacity: 1 };
      if (p.x === "r") return { radius: r, color: c.s, weight: 2, fillColor: c.bg, fillOpacity: 1, opacity: 1 };
      return { radius: r * 0.8, color: c.bg, weight: 0.8, fillColor: c.soft, fillOpacity: 1, opacity: 1 };
    }
    function bridgePopup(f) {
      const p = f.properties, t = el("table"); t.className = "popup-table";
      const row = (k, v) => { const tr = el("tr"); tr.appendChild(el("td", k)); tr.appendChild(el("td", v)); t.appendChild(tr); };
      row("Bridge", p.n || "(unnamed)");
      if (typeof p.on === "string" && p.on) row("Street in OSM", p.on);
      if (Object.prototype.hasOwnProperty.call(NAME_FROM, p.ns)) row("Name from", NAME_FROM[p.ns]);
      row("Rank", p.k + " of " + meta.bridges_count);
      row("Crosses", CROSS[p.x] || CROSS.o);
      row("Length", Math.round(p.l).toLocaleString() + " m");
      row("Route use", Number(p.b).toExponential(2));
      if (p.z) row("Zone", p.z);
      const d = el("div"); d.appendChild(t);
      (Array.isArray(p.o) ? p.o : []).filter((id) => /^[0-9]+$/.test(String(id))).slice(0, 3).forEach((id) => {
        const a = el("a", "OpenStreetMap way " + id);
        a.href = "https://www.openstreetmap.org/way/" + encodeURIComponent(id);
        a.target = "_blank"; a.rel = "noopener noreferrer";
        const q = el("div"); q.appendChild(a); d.appendChild(q);
      });
      return d;
    }
    const bridgeLayer = L.geoJSON(null, {
      pointToLayer: (f, ll) => L.circleMarker(ll, { renderer: bridgeRenderer }),
      style: bridgeStyle,
      onEachFeature: (f, l) => {
        l.bindPopup(() => bridgePopup(f));
        l.bindTooltip(() => el("span", f.properties.n || "(unnamed bridge)"), { direction: "top", opacity: 0.9 });
      },
    });
    const bridgeNums = L.layerGroup();      // the top N, numbered as on the bridge map
    function buildBridgeNums(g) {
      g.features.filter((f) => f.properties.t === 1)
        .sort((a, b) => b.properties.k - a.properties.k)         // rank 1 ends on top
        .forEach((f) => {
          const p = f.properties, [lon, lat] = f.geometry.coordinates;
          const icon = L.divIcon({ className: "bridge-num " + (p.x === "w" ? "w" : p.x === "r" ? "r" : "o"),
                                   html: "", iconSize: [24, 24] });
          const m = L.marker([lat, lon], { icon, keyboard: true, title: "Bridge " + p.k, riseOnHover: true,
                                           zIndexOffset: 1000 - p.k });
          m.on("add", () => { const e = m.getElement(); if (e) { e.textContent = String(p.k); e.setAttribute("aria-label", "Bridge " + p.k + ": " + (p.n || "unnamed")); } });
          m.bindPopup(() => bridgePopup(f));
          bridgeNums.addLayer(m);
        });
    }
    if (meta.has_bridges) {
      $("bridges-text").textContent = "Bigger = more of the shortest routes cross it; numbers = the top "
        + meta.bridges_top_n + " of " + meta.bridges_count + " bridges.";
      $("lyr-bridges").addEventListener("change", (ev) => {
        const on = ev.target.checked;
        $("bridges-note").hidden = !on;
        if (!on) { map.removeLayer(bridgeLayer); map.removeLayer(bridgeNums); return; }
        const show = () => { bridgeLayer.addTo(map); bridgeNums.addTo(map); };
        if (bridgeData) { show(); return; }
        getJSON(base + "bridges.geojson").then((g) => {
          bridgeData = g; bridgeLayer.addData(g); buildBridgeNums(g); show();
        }).catch((err) => { ev.target.checked = false; $("bridges-note").hidden = true; console.error(err); });
      });
    } else {
      $("lyr-bridges-label").style.display = "none";
    }

    const restyle = () => { bridgeLayer.setStyle(bridgeStyle); if (interData && interMode !== "off") showInter(); context.setStyle(ctxStyle); background.setStyle(bgStyle); sea.setStyle(seaStyle); overview.setStyle(style); chunks.eachLayer((l) => l.setStyle(style)); top.setStyle(() => ({ color: dark ? "#ffffff" : "#1f1410", weight: 4, opacity: 0.9 })); };

    function applyTheme(name) {
      const t = meta.themes[name];
      current = name; dark = !!t.dark;
      meta.colors = t.colors; meta.widths = t.widths;
      bufferColor = t.buffer || (dark ? "#2e3650" : "#bdb5a5");
      hlColor = dark ? "#ff7ad9" : "#5b3fa0";
      document.body.classList.toggle("dark", dark);
      if (tiles) tiles.setUrl(tileUrl(dark));
      $("map").style.background = t.background || (dark ? "#0b1020" : "#f3ecdd");
      const rs = document.documentElement.style;
      rs.setProperty("--map-bg", t.background || (dark ? "#0b1020" : "#f3ecdd"));
      if (t.label) rs.setProperty("--label", t.label); else rs.removeProperty("--label");
      if (t.street_label) rs.setProperty("--street-label", t.street_label); else rs.removeProperty("--street-label");
      ["bridge", "bridge_soft", "bridge_soft_text"].forEach((k) => {
        const v = t[k], name = "--" + k.replace(/_/g, "-");
        if (v && /^#[0-9a-fA-F]{3,8}$/.test(v)) rs.setProperty(name, v); else rs.removeProperty(name);
      });
      buildLegend(meta);
      restyle();
    }
    const sel = $("theme");
    if (names.length > 1) {
      names.forEach((n) => { const o = el("option", n.charAt(0).toUpperCase() + n.slice(1)); o.value = n; sel.appendChild(o); });
      sel.value = current;
      sel.addEventListener("change", (ev) => { userMode = true; applyTheme(ev.target.value); writeHash(); });
    } else {
      $("theme-row").style.display = "none";
    }
    applyTheme(current);
    writeHash();
    const slider = $("minclass");
    slider.max = String(meta.colors.length);
    const updateSlider = () => {
      const k = Number(slider.value), n = meta.colors.length;
      minClass = k - 1;
      $("minclass-val").textContent = String(k);
      $("minclass-share").textContent = k === 1 ? "(all streets)"
        : "(about the top " + Math.round((n - k + 1) / n * 100) + "%)";
      restyle();
    };
    slider.addEventListener("input", updateSlider);
    updateSlider();
    $("highlight").addEventListener("change", (ev) => { highlight = ev.target.value; restyle(); });
    $("lyr-top").addEventListener("change", (ev) => ev.target.checked ? top.addTo(map) : map.removeLayer(top));
    $("lyr-metro").addEventListener("change", (ev) => bnd.metro && (ev.target.checked ? bnd.metro.addTo(map) : map.removeLayer(bnd.metro)));
    $("lyr-buffer").addEventListener("change", (ev) => bnd.buffer && (ev.target.checked ? bnd.buffer.addTo(map) : map.removeLayer(bnd.buffer)));
    $("toggle").addEventListener("click", () => {
      const p = $("panel"); const c = p.classList.toggle("collapsed");
      $("toggle").textContent = c ? "Show" : "Hide"; $("toggle").setAttribute("aria-expanded", String(!c));
    });
    if (window.matchMedia("(max-width: 640px)").matches) $("toggle").click();
  }

  function buildLegend(meta) {
    const box = $("legend");
    box.textContent = "";
    const old = $("legend-labels"); if (old) old.remove();
    meta.colors.forEach((c, i) => { const s = el("span"); s.style.background = c; s.style.height = (4 + meta.widths[i] * 6) + "px"; box.appendChild(s); });
    const lab = el("div"); lab.id = "legend-labels"; lab.appendChild(el("span", "lowest")); lab.appendChild(el("span", "highest"));
    box.after(lab);
  }

  function buildCite(meta) {
    const c = meta.cite || {};
    const parts = [c.authors, c.title && ("“" + c.title + "”"), c.version && ("v" + c.version), "OSM snapshot " + meta.snapshot].filter(Boolean);
    const p = $("cite"); p.textContent = parts.join(". ") + ". ";
    if (c.doi) {
      const a = el("a", "https://doi.org/" + c.doi);
      a.href = "https://doi.org/" + encodeURIComponent(c.doi).replace(/%2F/g, "/");
      a.target = "_blank"; a.rel = "noopener noreferrer"; p.appendChild(a);
    }
  }

  function buildSignature(meta) {
    const f = $("signature");
    if (meta.logo) { const i = el("img"); i.src = meta.logo; i.alt = "Author logo"; f.appendChild(i); }
    f.appendChild(el("span", "Map: " + meta.author + " · ORCID " + meta.orcid));
  }
})();
