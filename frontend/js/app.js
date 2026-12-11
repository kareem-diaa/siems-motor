// P0 page: live values, the source badge and the simulated-data banner.

import { kpiCard, labelledText } from "./ui.js";
import { connectLive } from "./ws.js";

const KPIS = [
  { key: "va", title: "Voltage A", unit: "V", digits: 1 },
  { key: "vb", title: "Voltage B", unit: "V", digits: 1 },
  { key: "vc", title: "Voltage C", unit: "V", digits: 1 },
  { key: "freq", title: "Frequency", unit: "Hz", digits: 2 },
  { key: "ia", title: "Current A", unit: "A", digits: 2 },
  { key: "ib", title: "Current B", unit: "A", digits: 2 },
  { key: "ic", title: "Current C", unit: "A", digits: 2 },
  { key: "pf", title: "Power factor", unit: "", digits: 2 },
  { key: "p_w", title: "Active power", unit: "W", digits: 0 },
  { key: "energy_kwh", title: "Energy since start", unit: "kWh", digits: 3 },
  { key: "rpm", title: "Speed", unit: "rpm", digits: 0 },
  { key: "vib_rms", title: "Vibration (RMS)", unit: "g", digits: 3 },
  { key: "temp_c", title: "Motor temperature", unit: "°C", digits: 1 },
  { key: "temp_amb_c", title: "Ambient temperature", unit: "°C", digits: 1 },
];
const SOURCE_BADGES = {
  simulator: "SIMULATOR",
  replay: "REPLAY",
  serial: "USB SERIAL · LIVE",
  mqtt: "MQTT · LIVE",
};

const $ = (id) => document.getElementById(id);
let cards = {};
let shownClaim;

function showMessage(text) {
  $("message").textContent = text;
  $("message").hidden = !text;
}

/** Build the cards for one claim label. Without a label no number may be shown. */
function buildCards(claim) {
  shownClaim = claim;
  cards = {};
  $("kpis").replaceChildren();
  if (!claim) {
    showMessage("— Start a real-test session to show values from this sensor kit.");
    return;
  }
  for (const { key, ...options } of KPIS) {
    cards[key] = kpiCard({ ...options, claim });
    $("kpis").append(cards[key].element);
  }
  showMessage("");
}

async function showMotor() {
  const { simulator, claim } = await (await fetch("/api/health")).json();
  if (!simulator) return;
  const p = simulator.profile;
  const status = p.verified ? "" : " (placeholder nameplate, not verified)";
  const text =
    `${p.name}: ${p.rated_kw} kW, ${p.rated_v_ll} V ${p.connection}, ` +
    `${p.rated_i} A, ${p.rated_rpm} rpm${status}`;
  $("motor").replaceChildren(labelledText({ text, claim }));
}

function onReading({ reading, source, claim }) {
  $("source-badge").textContent = SOURCE_BADGES[source];
  $("simulated-banner").hidden = claim !== "Simulated";
  if (claim !== shownClaim) buildCards(claim);
  for (const [key, card] of Object.entries(cards)) card.set(reading[key]);
}

/** Old numbers must not look live, so they disappear when the data stops. */
function onSilence() {
  $("source-badge").textContent = "NO DATA";
  for (const card of Object.values(cards)) card.set(null);
}

connectLive({ onReading, onSilence });
showMotor();
