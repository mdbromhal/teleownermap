"use strict";
// Teleownermap web app. All text from the database goes in with textContent, never innerHTML.

const $ = (id) => document.getElementById(id);
const VIEWS = [
  ["documented", "Documented"],
  ["unverified", "+ unverified matches"],
  ["named_upstream", "+ named upstream (modeled)"],
];
const COLORS = {
  equity: "#4a4a4a", control: "#257de0", nominee: "#6a4ce2", unverified: "#f47230",
  modeled: "#8a8a8a", unknown: "#b8b8b8", public: "#f2a600",
};
const EDGE_TEXT = {
  equity: "owns", control: "controls", nominee: "nominee for", unverified: "possible match, unverified",
  modeled: "modeled (named upstream)", unknown: "unaccounted", public: "public shareholders",
};
let state = { entityId: null, data: null, view: "documented", cy: null, reviews: false };

// The token arrives once in the URL; the server keeps it in a cookie. Remove it from the
// address bar so it isn't bookmarked or shared by accident.
if (location.search.includes("token=")) history.replaceState(null, "", location.pathname + location.hash);

function el(tag, text, cls) {
  const e = document.createElement(tag);
  if (text != null) e.textContent = text;
  if (cls) e.className = cls;
  return e;
}
function pct(x) { return x == null ? "?" : (x * 100).toFixed(x * 100 % 1 ? 1 : 0) + "%"; }
function rng(r, f = pct) {
  if (!r) return "—";
  const a = f(r[0]), b = f(r[1]);
  return a === b ? a : `${a}–${b}`;
}
async function getJSON(url) {
  const r = await fetch(url, { credentials: "same-origin" });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.error || `HTTP ${r.status}`);
  return body;
}

async function postJSON(url, data) {
  const r = await fetch(url, {
    method: "POST", credentials: "same-origin",
    headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.error || `HTTP ${r.status}`);
  return body;
}

// --- Search -----------------------------------------------------------------------------------
$("searchForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const q = $("q").value.trim();
  if (!q) return;
  const list = $("hits");
  list.replaceChildren(el("li", "Searching…"));
  $("results").hidden = false;
  try {
    const { hits } = await getJSON(`/api/search?kind=${$("kind").value}&q=${encodeURIComponent(q)}`);
    list.replaceChildren();
    if (!hits.length) list.append(el("li", "No matches."));
    for (const h of hits) {
      const li = el("li");
      const a = el("a", h.name);
      a.tabIndex = 0;
      a.addEventListener("click", () => openEntity(h.entity_ids[0]));
      a.addEventListener("keydown", (e) => { if (e.key === "Enter") openEntity(h.entity_ids[0]); });
      li.append(a, el("span", h.entity_type, "pill"), el("span", h.kind, "pill"));
      const ids = Object.entries(h.identifiers || {}).map(([k, v]) => `${k} ${v}`).join(", ");
      const meta = [ids, h.entity_ids.length > 1 ? `${h.entity_ids.length} IDs` : h.entity_ids[0]];
      li.append(el("div", meta.filter(Boolean).join(" · "), "meta"));
      if (h.matched_name && h.matched_name !== h.name) li.append(el("div", `matched name: ${h.matched_name}`, "meta"));
      if (h.note) li.append(el("div", h.note, "meta"));
      for (const s of h.summary || []) li.append(el("div", s, "meta"));
      list.append(li);
    }
  } catch (e) { list.replaceChildren(el("li", `Search failed: ${e.message}`)); }
});

// --- Entity card ------------------------------------------------------------------------------
async function openEntity(id) {
  state.entityId = id;
  history.replaceState(null, "", `#entity=${encodeURIComponent(id)}&date=${$("date").value}`);
  $("entity").hidden = false;
  $("entName").textContent = "Loading…";
  $("entMeta").textContent = id;
  $("entBody").replaceChildren();
  try {
    const d = await getJSON(`/api/entity/${encodeURIComponent(id)}`);
    $("entName").textContent = d.names[0] || d.entity_id;
    const loc = Object.entries(d.location).map(([k, v]) => `${k}: ${v.join(", ")}`).join(" · ");
    $("entMeta").textContent = [`${d.entity_id}`, d.entity_type, d.kind, loc,
      d.license_count ? `${d.license_count} licenses` : ""].filter(Boolean).join(" · ");
    const body = $("entBody");
    for (const f of d.flags) body.append(el("p", `Flag: ${f}`, "note"));
    if (d.names.length > 1) body.append(el("p", `Other names: ${d.names.slice(1).join("; ")}`, "meta"));
    for (const [k, v] of Object.entries(d.identifiers)) body.append(el("p", `${k}: ${v.join(", ")}`, "meta"));
    if (d.roles.length) {
      body.append(el("h3", `Statements (${d.roles.length})`));
      const ul = el("ul");
      for (const r of d.roles) {
        const extra = [r.title, r.share, r.status, r.basis, r.date].filter(Boolean).join("; ");
        ul.append(el("li", `${r.direction} ${r.role}: ${r.other} (${extra})`));
      }
      body.append(ul);
    }
    if (d.candidates.length) {
      body.append(el("h3", "Possibly the same (never merged)"));
      const ul = el("ul");
      for (const c of d.candidates) {
        const li = el("li", `${c.other_name} [${c.other_id}] score ${c.score.toFixed(3)}: ${c.label}`);
        if (state.reviews && c.match_id) li.append(reviewButtons(c));
        ul.append(li);
      }
      body.append(ul);
      if (state.reviews) body.append(el("p", "Confirm / reject are saved (append-only) and change the documented and unverified views; unsure puts a match back to unreviewed.", "meta"));
    }
  } catch (e) { $("entName").textContent = `Could not load ${id}: ${e.message}`; return; }
  $("owners").hidden = false;
  runOwnership();
}

function reviewButtons(c) {
  const span = el("span", null, "review");
  for (const [status, label] of [["confirmed", "Confirm"], ["rejected", "Reject"], ["unsure", "Unsure"]]) {
    const b = el("button", label);
    b.type = "button";
    b.addEventListener("click", async () => {
      const note = status === "unsure" ? null : prompt(`${label} this match? Optional note (no personal details):`, "");
      if (note === null && status !== "unsure") return; // cancelled
      try {
        await postJSON("/api/review", { match_id: c.match_id, status, note: note || null });
        openEntity(state.entityId);
      } catch (e) { alert(`Could not save: ${e.message}`); }
    });
    span.append(" ", b);
  }
  return span;
}

// --- Ownership --------------------------------------------------------------------------------
$("run").addEventListener("click", runOwnership);

async function runOwnership() {
  if (!state.entityId) return;
  $("status").textContent = "Working it out (a few seconds)…";
  $("evidence").hidden = true;
  try {
    state.data = await getJSON(`/api/ownership/${encodeURIComponent(state.entityId)}?date=${$("date").value}`);
    $("status").textContent = "";
    renderTabs();
    renderView();
  } catch (e) { $("status").textContent = `Failed: ${e.message}`; }
}

function renderTabs() {
  const tabs = $("tabs");
  tabs.replaceChildren();
  for (const [key, label] of VIEWS) {
    const b = el("button", label);
    b.type = "button";
    b.setAttribute("role", "tab");
    b.setAttribute("aria-selected", String(key === state.view));
    b.addEventListener("click", () => { state.view = key; renderTabs(); renderView(); });
    tabs.append(b);
  }
}

function renderView() {
  const v = state.data.views[state.view];
  $("viewLabel").textContent = v.label;
  const m = $("metrics");
  m.replaceChildren();
  const metric = (label, value) => { const d = el("div", label); d.prepend(el("b", value)); m.append(d); };
  metric("unknown owner", rng(v.unknown_share));
  metric("public shareholders", rng(v.public_share));
  metric("entropy (bits)", rng(v.entropy_bits, (x) => Math.max(0, x).toFixed(2)));
  metric("known owners", rng(v.anonymity_set_size, String));
  metric("links walked", String(v.links));
  if (!v.exact) m.append(el("div", "bounds from a sample of share combinations", "pill warn"));

  const tb = $("ownerTable").querySelector("tbody");
  tb.replaceChildren();
  for (const o of v.owners) {
    const tr = el("tr");
    tr.append(el("td", rng(o.share), "num"));
    const td = el("td", o.name);
    if (o.kind !== "named") td.append(el("span", o.kind, "pill"));
    tr.append(td);
    tb.append(tr);
  }
  if (!v.owners.length) {
    const tr = el("tr"); const td = el("td", "No ownership filing found.", "note");
    td.colSpan = 2; tr.append(td); tb.append(tr);
  }
  const ul = $("controllers");
  ul.replaceChildren();
  for (const c of v.controllers) {
    const li = el("li", `${c.name} (${c.hops} hop${c.hops === 1 ? "" : "s"})`);
    if (c.without_equity) li.append(el("span", "no equity in the chain", "pill warn"));
    ul.append(li);
  }
  if (!v.controllers.length) ul.append(el("li", "No control links found.", "note"));
  const mt = $("matches");
  mt.replaceChildren();
  if (v.matches_used.length) {
    mt.append(el("h3", "Records pooled by entity matching"));
    const l = el("ul");
    for (const s of v.matches_used) l.append(el("li", s, "meta"));
    mt.append(l);
  }
  for (const c of v.overallocated) mt.append(el("p", `Owners of ${c} add up to more than 100% (scaled down).`, "note"));
  drawGraph(v.graph);
}

// --- Graph ------------------------------------------------------------------------------------
function drawGraph(gr) {
  const elements = [];
  const cut = (t) => (t.length > 40 ? t.slice(0, 39) + "…" : t);
  for (const n of gr.nodes) {
    const share = n.end_share ? ` (${rng(n.end_share)})` : "";
    const endpoint = n.role === "unknown" || n.role === "public";
    elements.push({ data: { id: n.id, full: n.name + share, short: endpoint ? "" : cut(n.name),
      type: n.type, role: n.role, raw: n } });
  }
  gr.edges.forEach((e, i) => {
    const share = e.kind === "control" ? "" : rng(e.share);
    const text = e.members ? `${EDGE_TEXT.control} (${e.members})`
      : e.kind === "equity" ? `owns ${share}` : `${EDGE_TEXT[e.kind] || e.kind}${share ? " " + share : ""}`;
    elements.push({ data: { id: `e${i}`, source: e.source, target: e.target, kind: e.kind, label: text, raw: e } });
  });
  if (state.cy) state.cy.destroy();
  const start = gr.nodes.find((n) => n.role === "start");
  state.cy = cytoscape({
    container: $("graph"),
    elements,
    wheelSensitivity: 0.3,
    layout: { name: "breadthfirst", roots: start ? [start.id] : undefined, directed: false, spacingFactor: 1.1, padding: 20 },
    style: [
      { selector: "node", style: { label: "data(short)", "font-size": 9, "text-wrap": "wrap", "text-max-width": 120,
        "text-valign": "bottom", "text-margin-y": 3, width: 16, height: 16, "background-color": "#7a7a7a", color: "#191919" } },
      { selector: "node[type = 'person']", style: { shape: "ellipse", "background-color": "#6a4ce2" } },
      { selector: "node[type = 'company']", style: { shape: "round-rectangle", "background-color": "#4a4a4a" } },
      { selector: "node[type = 'government']", style: { shape: "diamond", "background-color": "#008a17" } },
      { selector: "node[role = 'unknown']", style: { shape: "tag", "background-color": COLORS.unknown } },
      { selector: "node[role = 'public']", style: { shape: "tag", "background-color": COLORS.public } },
      { selector: "node[role = 'group']", style: { shape: "round-hexagon", width: 24, height: 24, "background-color": COLORS.control } },
      { selector: "node.show", style: { label: "data(full)", "z-index": 10, "text-background-color": "#fff", "text-background-opacity": 0.9 } },
      { selector: "node[role = 'start']", style: { width: 24, height: 24, "border-width": 3, "border-color": "#257de0", "font-weight": "bold" } },
      { selector: "edge", style: { width: 1.5, "curve-style": "bezier", "target-arrow-shape": "triangle", "arrow-scale": 0.8,
        label: "", "font-size": 8, color: "#555", "text-background-color": "#fff", "text-background-opacity": 0.8,
        "line-color": COLORS.equity, "target-arrow-color": COLORS.equity } },
      ...["control", "nominee", "unverified", "modeled", "unknown", "public"].map((k) => ({
        selector: `edge[kind = '${k}']`,
        style: { "line-color": COLORS[k], "target-arrow-color": COLORS[k],
          "line-style": k === "unverified" ? "dotted" : ["modeled", "control", "unknown", "public"].includes(k) ? "dashed" : "solid" },
      })),
      { selector: "edge.show, edge:selected", style: { label: "data(label)", "z-index": 10 } },
      { selector: ":selected", style: { "overlay-color": "#257de0", "overlay-opacity": 0.15 } },
    ],
  });
  state.cy.on("tap", "edge", (ev) => showEvidence(ev.target.data("raw"), ev.target.source().data("label"), ev.target.target().data("label")));
  state.cy.on("tap", "node", (ev) => showNode(ev.target.data("raw")));
  state.cy.on("mouseover", "node, edge", (ev) => ev.target.addClass("show"));
  state.cy.on("mouseout", "node, edge", (ev) => { if (!ev.target.selected()) ev.target.removeClass("show"); });
  state.cy.on("select", "node", (ev) => ev.target.addClass("show"));
  state.cy.on("unselect", "node", (ev) => ev.target.removeClass("show"));

  const lg = $("legend");
  lg.replaceChildren();
  for (const [k, cls] of [["equity", ""], ["control", "dash"], ["nominee", ""], ["unverified", "dot"], ["modeled", "dash"], ["unknown", "dash"], ["public", "dash"]]) {
    if (!gr.edges.some((e) => e.kind === k)) continue;
    const s = el("span", EDGE_TEXT[k], cls);
    s.style.setProperty("--c", COLORS[k]);
    lg.append(s);
  }
  $("hidden").textContent = gr.hidden_nodes || gr.hidden_edges
    ? `Not drawn: ${gr.hidden_nodes} parties and ${gr.hidden_edges} links that can carry less than ${pct(gr.min_share)} of ownership. They still count in the numbers on the left.`
    : "Hover for names and shares. Click a link to see the records behind it; click a party for details.";
}

// --- Evidence ---------------------------------------------------------------------------------
async function showEvidence(e, from, to) {
  const box = $("evBody");
  $("evidence").hidden = false;
  $("evTitle").textContent = `${from} → ${to}: ${EDGE_TEXT[e.kind] || e.kind} ${e.kind === "control" ? "" : rng(e.share)}`;
  box.replaceChildren();
  for (const n of e.notes) box.append(el("p", n, "note"));
  if (e.proposed) box.append(el("p", "From a proposed filing: the deal may not have closed.", "pill warn"));
  if (!e.rel_ids.length) {
    box.append(el("p", "No filing says this: it is the part of the company's ownership no record accounts for.", "meta"));
    return;
  }
  box.append(el("p", "Loading…", "meta"));
  try {
    const qs = e.rel_ids.map((r) => `rel=${encodeURIComponent(r)}`).join("&");
    const { statements } = await getJSON(`/api/evidence?${qs}`);
    box.lastChild.remove();
    for (const s of statements) {
      const div = el("div", null, "stmt");
      const t = el("table");
      const rows = [
        ["Statement", `${s.holder} — ${s.interest_type}${s.title_as_written ? " (" + s.title_as_written + ")" : ""} — ${s.subject}`],
        ["Share", s.share || "not stated"], ["Status", `${s.status}, ${s.basis}`],
        ["Dates", [s.filing_date && `filed ${s.filing_date}`, s.start_date && `from ${s.start_date}`, s.end_date && `until ${s.end_date}`].filter(Boolean).join(", ") || "—"],
        ["Source", [s.publisher, s.source_title, s.snapshot && `snapshot ${s.snapshot}`].filter(Boolean).join(" · ") || "—"],
        ["Where", s.locator || "—"], ["Record", s.record_id || "—"],
      ];
      for (const [k, val] of rows) { const tr = el("tr"); tr.append(el("td", k), el("td", val)); t.append(tr); }
      if (s.url && /^https?:\/\//.test(s.url)) {
        const tr = el("tr"); const td = el("td"); const a = el("a", s.url);
        a.href = s.url; a.target = "_blank"; a.rel = "noopener noreferrer";
        td.append(a); tr.append(el("td", "Link"), td); t.append(tr);
      }
      div.append(t);
      box.append(div);
    }
  } catch (err) { box.replaceChildren(el("p", `Could not load evidence: ${err.message}`, "note")); }
  $("evidence").scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function showNode(n) {
  const box = $("evBody");
  $("evidence").hidden = false;
  box.replaceChildren();
  if (n.role === "group") {
    $("evTitle").textContent = `${n.name}: control links only, drawn as one node (all are listed under Control too)`;
    const t = el("table");
    for (const m of n.members) {
      const tr = el("tr");
      const td = el("td");
      const ev = el("button", "Evidence"); ev.type = "button";
      ev.addEventListener("click", () => showEvidence({ kind: "control", share: [0, 0], notes: [], rel_ids: m.rel_ids, proposed: false }, m.name, "the company it controls"));
      const op = el("button", "Open"); op.type = "button";
      op.addEventListener("click", () => openEntity(m.id));
      td.append(ev, " ", op);
      tr.append(el("td", `${m.name}${m.without_equity ? " (no equity in the chain)" : ""}`), el("td", m.type), td);
      t.append(tr);
    }
    box.append(t);
    return;
  }
  $("evTitle").textContent = `${n.name} [${n.id}]`;
  const facts = [
    n.end_share && `Ownership ends here: ${rng(n.end_share)}`,
    n.flow_ub != null && `Up to ${pct(n.flow_ub)} of the licensee's ownership can pass through this party`,
    n.control_hops != null && `Controls the chain (${n.control_hops} hop${n.control_hops === 1 ? "" : "s"})${n.without_equity ? ", with no equity in it" : ""}`,
  ].filter(Boolean);
  for (const f of facts) box.append(el("p", f, "meta"));
  if (n.role !== "unknown" && n.role !== "public" && n.id !== state.entityId) {
    const b = el("button", "Open this party");
    b.type = "button";
    b.addEventListener("click", () => openEntity(n.id));
    box.append(b);
  }
}

// --- Start ------------------------------------------------------------------------------------
// A link like #entity=frn:0023917453&date=2026-10-25 opens that entity directly.
getJSON("/api/info").then((info) => {
  state.reviews = !!info.reviews;
  const h = new URLSearchParams(location.hash.slice(1));
  $("date").value = /^\d{4}-\d{2}-\d{2}$/.test(h.get("date") || "") ? h.get("date") : info.default_snapshot;
  if (VIEWS.some(([k]) => k === h.get("view"))) state.view = h.get("view");
  if (h.get("entity")) openEntity(h.get("entity"));
}).catch(() => {
  document.body.prepend(el("p", "Not authorized: open the link printed when the app started.", "card"));
});
