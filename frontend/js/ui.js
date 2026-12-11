// UI helpers. Every number on screen is created here and must carry a claim label (CLAUDE.md §2).
// A missing or unknown claim throws. "No data" is the explicit NO_CLAIM, never a guess.

export const MISSING = "—";
export const CLAIMS = ["Measured", "Simulated", "Projected", "Targeted"];
/** Shown on the badge when there is no data (CLAUDE.md §2 rule 7). */
export const NO_CLAIM = "—";

/** Turn a claim from the API (null = no data) into something the helpers accept. */
export function claimOf(value) {
  return value ?? NO_CLAIM;
}

function checkClaim(claim) {
  if (claim !== NO_CLAIM && !CLAIMS.includes(claim)) {
    throw new Error(`A valid claim label is required, got: ${claim}`);
  }
}

/** Create an element. props: class, text, on* handlers, anything else is an attribute. */
export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined));
  return node;
}

/** Format a number, or "—" when it is missing. Never 0 for a missing value. */
export function fmt(value, digits = 2) {
  return Number.isFinite(value) ? value.toFixed(digits) : MISSING;
}

/** A visible claim label. Throws when the claim is missing or unknown. */
export function claimBadge(claim) {
  checkClaim(claim);
  const kind = claim === NO_CLAIM ? "none" : claim.toLowerCase();
  return el("span", { class: `badge badge-${kind}`, text: claim });
}

/** Put a claim on an element that owns a badge slot. Used by every card, chart and table. */
function labelled(element, slot, claim) {
  const apply = (value) => {
    checkClaim(value);
    element.dataset.claim = value === NO_CLAIM ? "none" : value;
    slot.replaceChildren(claimBadge(value));
  };
  apply(claim);
  return apply;
}

function panelHead(title, level = "h2") {
  const slot = el("span");
  return { head: el("div", { class: "panel-head" }, el(level, { text: title }), slot), slot };
}

/** A small inline line chart. */
function sparkline(values) {
  const finite = values.filter(Number.isFinite);
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "spark");
  svg.setAttribute("viewBox", "0 0 100 24");
  svg.setAttribute("preserveAspectRatio", "none");
  if (finite.length < 2) return svg;
  const lo = Math.min(...finite);
  const span = Math.max(...finite) - lo || 1;
  const points = values
    .map((v, i) => (Number.isFinite(v) ? `${(i / (values.length - 1)) * 100},${22 - ((v - lo) / span) * 20}` : null))
    .filter(Boolean)
    .join(" ");
  const line = document.createElementNS("http://www.w3.org/2000/svg", "polyline");
  line.setAttribute("points", points);
  line.setAttribute("fill", "none");
  line.setAttribute("stroke", "currentColor");
  line.setAttribute("stroke-width", "1.5");
  line.setAttribute("vector-effect", "non-scaling-stroke");
  svg.append(line);
  return svg;
}

/** One KPI. Returns { element, set(value), setClaim(claim), setSpark(values) }. */
export function kpiCard({ title, unit = "", digits = 2, claim, note = "", spark = true }) {
  const { head, slot } = panelHead(title);
  const element = el("section", { class: "kpi" });
  const setClaim = labelled(element, slot, claim);
  const number = el("span", { class: "num", text: MISSING });
  const line = el("p", { class: "kpi-value" }, number, el("span", { class: "unit", text: unit }));
  const sparkSlot = el("div");
  element.append(head, line);
  if (note) element.append(el("p", { class: "kpi-note", text: note }));
  if (spark) element.append(sparkSlot);
  return {
    element,
    setClaim,
    set(value) {
      number.textContent = fmt(value, digits);
    },
    setSpark(values) {
      if (spark) sparkSlot.replaceChildren(sparkline(values));
    },
  };
}

/** A panel with a chart area. Returns { element, body, setClaim }. */
export function chartPanel({ title, claim, height = 320 }) {
  const { head, slot } = panelHead(title);
  const element = el("section", { class: "chart-panel" });
  const setClaim = labelled(element, slot, claim);
  const body = el("div", { class: "chart-body", style: `height:${height}px` });
  element.append(head, body);
  return { element, body, setClaim };
}

/** A panel with a table (or any block) inside. Returns { element, body, setClaim }. */
export function tablePanel({ title, claim }) {
  const { head, slot } = panelHead(title);
  const element = el("section", { class: "table-panel" });
  const setClaim = labelled(element, slot, claim);
  const body = el("div");
  element.append(head, body);
  return { element, body, setClaim };
}

/** Build a table from column names and rows of DOM-ready values (strings or nodes). */
export function dataTable(columns, rows, numericColumns = []) {
  const head = el("tr", {}, columns.map((c) => el("th", { text: c })));
  const body = rows.map((row) =>
    el("tr", {}, row.map((cell, i) => el("td", { class: numericColumns.includes(i) ? "num" : "" }, cell))),
  );
  return el("table", { class: "data" }, el("thead", {}, head), el("tbody", {}, body));
}

/** A short message at the bottom right. */
export function toast(text, kind = "info") {
  const box = document.getElementById("toasts");
  const node = el("div", { class: `toast ${kind}`, text });
  box.append(node);
  setTimeout(() => node.remove(), 4500);
}

/** Clock text for seconds relative to a moment: "-02:30" or "01:05". */
export function clock(seconds) {
  const sign = seconds < 0 ? "-" : "";
  const s = Math.round(Math.abs(seconds));
  return `${sign}${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}
