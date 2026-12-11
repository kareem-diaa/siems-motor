// Live Overview: motor state, health placeholder, active alerts and live values with sparklines.

import { el, kpiCard, tablePanel, claimOf, NO_CLAIM } from "../ui.js";
import { liveClaim } from "../store.js";

// source: "reading" values come from the device, "derived" ones are computed by the backend.
const KPIS = [
  { key: "va", title: "Voltage A", unit: "V", digits: 1 },
  { key: "vb", title: "Voltage B", unit: "V", digits: 1 },
  { key: "vc", title: "Voltage C", unit: "V", digits: 1 },
  { key: "freq", title: "Frequency", unit: "Hz", digits: 2 },
  { key: "ia", title: "Current A", unit: "A", digits: 2 },
  { key: "ib", title: "Current B", unit: "A", digits: 2 },
  { key: "ic", title: "Current C", unit: "A", digits: 2 },
  { key: "imbalance_pct", title: "Current imbalance", unit: "%", digits: 1, derived: true },
  { key: "pf", title: "Power factor", unit: "", digits: 2 },
  { key: "p_w", title: "Active power", unit: "W", digits: 0 },
  { key: "energy_kwh", title: "Energy since device start", unit: "kWh", digits: 3 },
  { key: "rpm", title: "Speed", unit: "rpm", digits: 0 },
  { key: "vib_rms", title: "Vibration (RMS)", unit: "g", digits: 3 },
  { key: "temp_c", title: "Motor temperature", unit: "°C", digits: 1 },
  { key: "temp_amb_c", title: "Ambient temperature", unit: "°C", digits: 1 },
  { key: "temp_rise", title: "Temperature rise", unit: "°C", digits: 1, derived: true },
];

export function mount(root, { store, api, subscribe }) {
  const pill = el("span", { class: "state-pill", text: "—" });
  const header = el("div", { class: "toolbar" }, pill, el("span", { text: "Motor state, derived from the phase currents" }));

  // Health score is built in P2. Until a model exists the card shows "—" with no claim.
  const health = kpiCard({
    title: "Health score",
    unit: "/ 100",
    claim: NO_CLAIM,
    note: "Model not trained yet (P2).",
    spark: false,
  });

  const alertPanel = tablePanel({ title: "Active alerts", claim: NO_CLAIM });
  const cards = Object.fromEntries(KPIS.map(({ key, ...options }) => [key, kpiCard({ ...options, claim: NO_CLAIM })]));
  const grid = el("div", { class: "kpi-grid" }, health.element, ...Object.values(cards).map((c) => c.element));
  root.append(el("h2", { class: "page-title", text: "Live Overview" }), header, el("div", { class: "stack" }, alertPanel.element, grid));

  async function loadAlerts() {
    try {
      const { alerts } = await api.get("/api/alerts");
      const open = alerts.filter((a) => a.ended === null);
      alertPanel.body.replaceChildren(
        open.length
          ? el("ul", {}, open.map((a) => el("li", {}, el("span", { class: `sev-${a.severity}`, text: `${a.severity.toUpperCase()} ` }), `${a.type}: ${a.explanation}`)))
          : el("p", { class: "muted", text: "No active alerts." }),
      );
    } catch {
      // keep the previous list
    }
  }

  function draw() {
    const claim = claimOf(liveClaim());
    const message = store.silent ? null : store.latest;
    const state = message?.state ?? null;
    pill.textContent = state ?? "—";
    pill.className = `state-pill ${state ? `state-${state}` : ""}`;
    alertPanel.setClaim(claim);
    for (const { key, derived } of KPIS) {
      const card = cards[key];
      card.setClaim(claim);
      const value = message ? (derived ? message.derived?.[key] : message.reading[key]) : null;
      card.set(value);
      card.setSpark(store.history[key] ?? []);
    }
  }

  const stop = subscribe(draw);
  const timer = setInterval(loadAlerts, 2000);
  loadAlerts();
  draw();
  return {
    unmount() {
      stop();
      clearInterval(timer);
    },
  };
}
