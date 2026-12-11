// Energy, Cost & CO₂: what a session used (Measured/Simulated), and the factory case (Projected).

import { el, kpiCard, tablePanel, dataTable, claimOf, NO_CLAIM, fmt } from "../ui.js";

const SESSION_CARDS = [
  { key: "kwh", title: "Energy used", unit: "kWh", digits: 3 },
  { key: "egp", title: "Cost", unit: "EGP", digits: 2 },
  { key: "usd", title: "Cost", unit: "USD", digits: 2 },
  { key: "kgco2", title: "CO₂", unit: "kg", digits: 3 },
  { key: "duration_s", title: "Duration", unit: "s", digits: 0 },
  { key: "device_kwh", title: "Device energy counter", unit: "kWh", digits: 3, note: "Cross-check: the sensor's own counter." },
  { key: "mismatch_pct", title: "Difference to counter", unit: "%", digits: 1, note: "Integrated power vs device counter." },
];
const IDLE_CARDS = [
  { title: "Idle energy", unit: "kWh" },
  { title: "Idle cost", unit: "EGP" },
  { title: "Idle CO₂", unit: "kg" },
];
const SCENARIO_NAMES = { low: "Low", base: "Base", high: "High" };

export function mount(root, { api }) {
  let scope = "live";
  const scopeSelect = el("select");
  const cards = Object.fromEntries(SESSION_CARDS.map(({ key, ...o }) => [key, kpiCard({ ...o, claim: NO_CLAIM, spark: false })]));
  const idle = IDLE_CARDS.map((o) => kpiCard({ ...o, claim: NO_CLAIM, spark: false, note: "Idle detection arrives in P2." }));
  const message = el("p", { class: "muted" });
  const factory = el("div", { class: "stack" });

  root.append(
    el("h2", { class: "page-title", text: "Energy, Cost & CO₂" }),
    el("div", { class: "toolbar" }, el("label", {}, "Data: ", scopeSelect), message),
    el("h3", { text: "This run or session" }),
    el("div", { class: "kpi-grid" }, ...Object.values(cards).map((c) => c.element)),
    el("h3", { text: "Idle running" }),
    el("div", { class: "kpi-grid" }, ...idle.map((c) => c.element)),
    el("h3", { text: "Factory case: 55 kW compressor (not measured here)" }),
    factory,
  );

  scopeSelect.addEventListener("change", () => { scope = scopeSelect.value; refresh(); });

  async function loadScopes() {
    const sessions = await api.get("/api/sessions");
    scopeSelect.replaceChildren(el("option", { value: "live", text: "Live run" }), ...sessions.map((s) => el("option", { value: s.id, text: `${s.name} (${s.claim ?? "—"})` })));
    scopeSelect.value = scope;
  }

  async function refresh() {
    let data;
    try {
      data = await api.get("/api/energy", { scope });
    } catch (error) {
      message.textContent = error.message;
      return;
    }
    const claim = claimOf(data.claim);
    message.textContent = data.energy ? "" : "Not enough data yet.";
    for (const [key, card] of Object.entries(cards)) {
      card.setClaim(claim);
      card.set(data.energy?.[key] ?? null);
    }
  }

  async function loadFactory() {
    const f = await api.get("/api/factory-case");
    const baseline = [
      ["Baseline energy", f.baseline.kwh_yr, "kWh/yr", 0],
      ["Baseline cost", f.baseline.egp_yr, "EGP/yr", 0],
      ["Baseline cost", f.baseline.usd_yr, "USD/yr", 0],
      ["Baseline CO₂", f.baseline.tco2_yr, "t/yr", 1],
    ].map(([title, value, unit, digits]) => {
      const card = kpiCard({ title, unit, digits, claim: "Projected", spark: false });
      card.set(value);
      return card.element;
    });
    // The percentages are goals (Targeted); the values computed from them are Projected.
    const goals = tablePanel({ title: "Savings scenarios (goals)", claim: "Targeted" });
    goals.body.append(dataTable(["Scenario", "Saving"], f.scenarios.map((s) => [SCENARIO_NAMES[s.name], `${fmt(s.pct, 0)} %`])));
    const results = tablePanel({ title: "What those savings would be worth (calculated)", claim: "Projected" });
    results.body.append(
      dataTable(
        ["Scenario", "kWh/yr", "EGP/yr", "USD/yr", "tCO₂/yr"],
        f.scenarios.map((s) => [SCENARIO_NAMES[s.name], fmt(s.kwh_yr, 0), fmt(s.egp_yr, 0), fmt(s.usd_yr, 0), fmt(s.tco2_yr, 2)]),
        [1, 2, 3, 4],
      ),
    );
    const money = tablePanel({ title: `Pilot economics: 3 motors, 5 years (CAPEX ${f.capex_usd} USD, OPEX ${f.opex_usd_yr} USD/yr)`, claim: "Projected" });
    money.body.append(
      dataTable(
        ["Case", "Payback (years)", "NPV (USD)", "ROI (%)"],
        f.finance.map((r) => [r.case, fmt(r.payback_yr, 2), fmt(r.npv_usd, 0), fmt(r.roi_pct, 0)]),
        [1, 2, 3],
      ),
    );
    factory.replaceChildren(
      el("div", { class: "kpi-grid" }, ...baseline),
      el("div", { class: "two-col" }, goals.element, results.element),
      money.element,
      el("p", { class: "muted", text: f.source }),
    );
  }

  loadScopes().then(refresh);
  loadFactory();
  const timer = setInterval(() => scope === "live" && refresh(), 3000);
  return { unmount: () => clearInterval(timer) };
}
