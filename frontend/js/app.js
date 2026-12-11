// App shell: top bar, banner, navigation, live connection and the hash router.

import { api } from "./api.js";
import { el } from "./ui.js";
import { initTheme } from "./theme.js";
import { pushReading, setHealth, setSilent, store, subscribe } from "./store.js";
import { connectLive } from "./ws.js";

import * as overview from "./pages/overview.js";
import * as trends from "./pages/trends.js";
import * as overlay from "./pages/overlay.js";
import * as alerts from "./pages/alerts.js";
import * as energy from "./pages/energy.js";
import * as report from "./pages/report.js";
import * as settings from "./pages/settings.js";

const PAGES = [
  ["overview", "Live Overview", overview],
  ["trends", "Trends", trends],
  ["overlay", "Baseline vs Live", overlay],
  ["alerts", "Alerts", alerts],
  ["energy", "Energy, Cost & CO₂", energy],
  ["report", "Fault Test Report", report],
  ["settings", "Settings", settings],
];
const SOURCE_BADGES = {
  simulator: "SIMULATOR",
  replay: "REPLAY",
  serial: "USB SERIAL · LIVE",
  mqtt: "MQTT · LIVE",
};

const $ = (id) => document.getElementById(id);
let current = null;

// ---- top bar and banner (re-drawn on every store update) ----

function drawShell() {
  const { health, latest, silent } = store;
  const source = health?.source;
  $("source-badge").textContent = silent || !latest ? "NO DATA" : (SOURCE_BADGES[latest.source] ?? latest.source);
  $("conn-dot").classList.toggle("on", !silent);

  const banner = $("banner");
  const simulated = source === "simulator" || (!silent && latest?.claim === "Simulated");
  const replay = !silent && latest?.source === "replay" && latest?.claim === "Measured";
  banner.hidden = !(simulated || replay);
  banner.className = simulated ? "simulated" : "replay";
  banner.textContent = simulated
    ? "SIMULATED DATA: not a real measurement"
    : "REPLAY: recorded lab run (Measured), not live";

  drawMotor(health);
}

let motorKey = "";
function drawMotor(health) {
  const p = health?.simulator?.profile;
  const key = JSON.stringify(p ?? null);
  if (key === motorKey) return;
  motorKey = key;
  if (!p) return $("motor").replaceChildren();
  // A hand-typed nameplate is an "Unverified input", never a claim (CLAUDE.md §2 rule 7).
  const text = `${p.name}: ${p.rated_kw} kW, ${p.rated_v_ll} V ${p.connection}, ${p.rated_i} A, ${p.rated_rpm} rpm `;
  $("motor").replaceChildren(text, p.verified ? "" : el("span", { class: "unverified", text: "Unverified input" }));
}

// ---- router ----

function buildNav() {
  $("nav").replaceChildren(...PAGES.map(([id, title]) => el("a", { href: `#/${id}`, "data-page": id, text: title })));
}

function route() {
  const id = location.hash.replace("#/", "") || "overview";
  const page = PAGES.find(([name]) => name === id) ?? PAGES[0];
  current?.unmount?.();
  for (const link of $("nav").children) link.classList.toggle("active", link.dataset.page === page[0]);
  const root = $("page");
  root.replaceChildren();
  try {
    current = page[2].mount(root, { store, api, subscribe }) ?? null;
  } catch (error) {
    current = null;
    root.replaceChildren(el("p", { class: "empty", text: `This page failed to load: ${error.message}` }));
    console.error(error);
  }
}

// ---- start ----

async function pollHealth() {
  try {
    setHealth(await api.get("/api/health"));
  } catch {
    // server not reachable: the connection dot already shows it
  }
}

initTheme($("theme-toggle"));
buildNav();
subscribe(drawShell);
connectLive({
  onReading: (message) => {
    if (message.type === "reading") pushReading(message);
  },
  onSilence: setSilent,
});
pollHealth().then(route);
setInterval(pollHealth, 2000);
window.addEventListener("hashchange", route);
