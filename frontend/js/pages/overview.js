// Live Overview: motor state, health score with its reasons, active alerts and live values.

import { el, kpiCard, chartPanel, tablePanel, claimOf, fmt, NO_CLAIM } from "../ui.js";
import { cssVar, makeChart } from "../charts.js";
import { liveClaim } from "../store.js";

// Why there may be no score. "ok" has a score; every other status shows "—" and says why.
const STATUS_TEXT = {
  no_model: "Train baseline in Settings.",
  warming_up: "Collecting the first 30 s window.",
  not_steady: "The motor is stopped or starting: health is paused until it runs steadily.",
  incomplete: "A sensor the model needs is missing, so there is no score.",
};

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

  // Health score: a gauge from the trained model. Without a model or data it shows "—".
  const gauge = chartPanel({ title: "Health score (0-100)", claim: NO_CLAIM, height: 250 });
  const gaugeChart = makeChart(gauge.body);
  const healthNote = el("p", { class: "kpi-note", text: STATUS_TEXT.no_model });
  gauge.element.append(healthNote);
  const why = tablePanel({ title: "Why this score", claim: NO_CLAIM });
  let healthNow = null; // last /api/health/live answer

  const alertPanel = tablePanel({ title: "Active alerts", claim: NO_CLAIM });
  const cards = Object.fromEntries(KPIS.map(({ key, ...options }) => [key, kpiCard({ ...options, claim: NO_CLAIM })]));
  const grid = el("div", { class: "kpi-grid" }, ...Object.values(cards).map((c) => c.element));
  root.append(
    el("h2", { class: "page-title", text: "Live Overview" }),
    header,
    el("div", { class: "stack" }, el("div", { class: "two-col" }, gauge.element, why.element), alertPanel.element, grid),
  );

  async function loadHealth() {
    try {
      healthNow = await api.get("/api/health/live");
    } catch {
      healthNow = null;
    }
    drawHealth();
  }

  function gaugeOption(score) {
    const hasScore = Number.isFinite(score);
    return {
      animation: false,
      series: [
        {
          type: "gauge",
          min: 0,
          max: 100,
          startAngle: 200,
          endAngle: -20,
          radius: "92%",
          axisLine: { lineStyle: { width: 22, color: [[0.5, cssVar("--bad")], [0.8, cssVar("--warn")], [1, cssVar("--ok")]] } },
          pointer: { show: hasScore, width: 6, itemStyle: { color: cssVar("--text") } },
          axisTick: { show: false },
          splitLine: { show: false },
          axisLabel: { color: cssVar("--muted"), distance: 28, fontSize: 14 },
          anchor: { show: hasScore, size: 10, itemStyle: { color: cssVar("--text") } },
          detail: {
            valueAnimation: false,
            offsetCenter: [0, "62%"],
            fontSize: 44,
            fontWeight: 700,
            color: cssVar("--text"),
            formatter: (v) => (hasScore ? fmt(v, 0) : "—"),
          },
          data: [{ value: hasScore ? score : 0 }],
        },
      ],
    };
  }

  function drawHealth() {
    const live = !store.silent && healthNow;
    const ok = live && healthNow.status === "ok";
    const claim = ok ? claimOf(healthNow.claim) : NO_CLAIM;
    gauge.setClaim(claim);
    why.setClaim(claim);
    const score = ok ? healthNow.score : null;
    gaugeChart.render(() => gaugeOption(score));
    healthNote.textContent = ok
      ? `${healthNow.band}: ≥ 80 Healthy, 50-79 Watch, below 50 Alert.`
      : store.silent
        ? "No data is arriving."
        : (STATUS_TEXT[healthNow?.status] ?? STATUS_TEXT.no_model);
    if (!ok) {
      return why.body.replaceChildren(el("p", { class: "muted", text: "The reasons appear when a score is available." }));
    }
    const reasons = healthNow.contributors.filter((c) => c.significant);
    why.body.replaceChildren(
      el("h3", { text: "Top contributors" }),
      reasons.length
        ? el("ul", {}, reasons.map((c) => el("li", { text: c.text })))
        : el("p", { class: "muted", text: "All features are within their normal range." }),
      el("h3", { text: "Fault hints (rules, not diagnoses)" }),
      healthNow.hints.length
        ? el("ul", {}, healthNow.hints.map((h) => el("li", { text: h.text })))
        : el("p", { class: "muted", text: "No fault pattern matches." }),
    );
  }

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
    drawHealth();
    for (const { key, derived } of KPIS) {
      const card = cards[key];
      card.setClaim(claim);
      const value = message ? (derived ? message.derived?.[key] : message.reading[key]) : null;
      card.set(value);
      card.setSpark(store.history[key] ?? []);
    }
  }

  const stop = subscribe(draw);
  const timer = setInterval(() => { loadAlerts(); loadHealth(); }, 2000);
  loadAlerts();
  loadHealth();
  draw();
  return {
    unmount() {
      stop();
      clearInterval(timer);
      gaugeChart.destroy();
    },
  };
}
