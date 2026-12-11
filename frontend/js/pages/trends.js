// Trends (plain): signals over time for the live run or a recorded session.
// Time is relative to the latest reading of the selection, never the wall clock.

import { el, chartPanel, claimOf, NO_CLAIM } from "../ui.js";
import { baseOption, cssVar, downloadPng, makeChart } from "../charts.js";

const CHARTS = [
  { title: "Mean current", unit: "A", signals: [["i_mean", "Mean current"]] },
  { title: "Active power", unit: "W", signals: [["p_w", "Active power"]] },
  { title: "Vibration (RMS)", unit: "g", signals: [["vib_rms", "Vibration"]] },
  { title: "Temperature", unit: "°C", signals: [["temp_c", "Motor"], ["temp_amb_c", "Ambient"]] },
];
const RANGES = [["Last 5 min", 300], ["Last 30 min", 1800], ["All", null]];

export function mount(root, { api }) {
  let scope = "live";
  let range = 300;
  const scopeSelect = el("select");
  const rangeButtons = RANGES.map(([label, value]) =>
    el("button", { class: "btn", type: "button", text: label, onclick: () => { range = value; refresh(); } }),
  );
  const message = el("p", { class: "empty", hidden: true });
  const panels = CHARTS.map((spec) => {
    const panel = chartPanel({ title: `${spec.title} (${spec.unit})`, claim: NO_CLAIM, height: 280 });
    const handle = makeChart(panel.body);
    const save = el("button", { class: "btn", type: "button", text: "PNG", onclick: () => downloadPng(handle.chart, `siems-${spec.title}.png`) });
    panel.element.querySelector(".panel-head").prepend(save);
    return { spec, panel, handle };
  });
  root.append(
    el("h2", { class: "page-title", text: "Trends" }),
    el("div", { class: "toolbar" }, el("label", {}, "Data: ", scopeSelect), ...rangeButtons),
    message,
    el("div", { class: "stack" }, panels.map((p) => p.panel.element)),
  );

  async function loadScopes() {
    const sessions = await api.get("/api/sessions");
    scopeSelect.replaceChildren(
      el("option", { value: "live", text: "Live run" }),
      ...sessions.map((s) => el("option", { value: s.id, text: `${s.name} (${s.claim ?? "—"})` })),
    );
    scopeSelect.value = scope;
  }
  scopeSelect.addEventListener("change", () => { scope = scopeSelect.value; refresh(); });

  async function refresh() {
    rangeButtons.forEach((b, i) => b.classList.toggle("active", RANGES[i][1] === range));
    const signals = [...new Set(CHARTS.flatMap((c) => c.signals.map(([key]) => key)))].join(",");
    let data;
    try {
      data = await api.get("/api/series", range ? { scope, signals, range_s: range } : { scope, signals });
    } catch (error) {
      message.textContent = error.message;
      message.hidden = false;
      return;
    }
    message.hidden = data.n_raw > 0;
    message.textContent = "No data yet.";
    for (const { spec, panel, handle } of panels) {
      panel.setClaim(claimOf(data.claim));
      handle.render(() => trendOption(spec, data));
    }
  }

  /** Built on demand, so the colours are read from the current theme. */
  function trendOption(spec, data) {
    const colors = [cssVar("--accent"), cssVar("--warn")];
    const option = baseOption({ unit: spec.unit, xName: "seconds before the latest reading" });
    option.series = spec.signals.map(([key, name], i) => ({
      name,
      type: "line",
      showSymbol: false,
      connectNulls: false,
      color: colors[i],
      data: data.x.map((x, j) => [x, data.series[key][j]]),
    }));
    option.dataZoom = [{ type: "inside" }];
    return option;
  }

  loadScopes().then(refresh);
  const timer = setInterval(() => scope === "live" && refresh(), 3000);
  return {
    unmount() {
      clearInterval(timer);
      panels.forEach((p) => p.handle.destroy());
    },
  };
}
