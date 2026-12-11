// Baseline vs Live Overlay: the normal band of a healthy session with the live curve on top.

import { el, chartPanel, tablePanel, dataTable, claimOf, NO_CLAIM, fmt, clock, toast } from "../ui.js";
import { baseOption, cssVar, makeChart } from "../charts.js";

const SIGNALS = [
  ["i_mean", "Mean current (A)"],
  ["p_w", "Active power (W)"],
  ["pf", "Power factor"],
  ["rpm", "Speed (rpm)"],
  ["vib_rms", "Vibration RMS (g)"],
  ["temp_c", "Motor temperature (°C)"],
];
const KEY = "siems-baseline";

function remembered() {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}
function remember(id) {
  try {
    localStorage.setItem(KEY, id);
  } catch {
    // storage blocked: the choice is not kept
  }
}

export function mount(root, { api, store }) {
  let signal = "vib_rms";
  let baseline = remembered();
  let scope = "live";
  const signalSelect = el("select", {}, SIGNALS.map(([v, t]) => el("option", { value: v, text: t })));
  const baselineSelect = el("select");
  const scopeSelect = el("select");
  const record = el("button", { class: "btn primary", type: "button" });
  const info = el("p", { class: "muted" });

  const chart = chartPanel({ title: "Normal band vs live curve", claim: NO_CLAIM, height: 460 });
  const handle = makeChart(chart.body);
  const empty = el("p", { class: "empty" });
  const table = tablePanel({ title: "Where the live curve leaves the normal band", claim: NO_CLAIM });
  root.append(
    el("h2", { class: "page-title", text: "Baseline vs Live Overlay" }),
    el("div", { class: "toolbar" },
      el("label", {}, "Signal: ", signalSelect),
      el("label", {}, "Baseline (healthy session): ", baselineSelect),
      el("label", {}, "Compare: ", scopeSelect),
      record),
    info, empty, el("div", { class: "stack" }, chart.element, table.element),
  );

  signalSelect.value = signal;
  signalSelect.addEventListener("change", () => { signal = signalSelect.value; refresh(); });
  baselineSelect.addEventListener("change", () => { baseline = baselineSelect.value || null; if (baseline) remember(baseline); refresh(); });
  scopeSelect.addEventListener("change", () => { scope = scopeSelect.value; refresh(); });

  function recording() {
    return store.health?.session ?? null;
  }
  function drawRecord() {
    const running = recording();
    record.textContent = running ? `Stop recording "${running.name}"` : "Record baseline now";
  }
  record.addEventListener("click", async () => {
    try {
      if (recording()) {
        const done = await api.post("/api/sessions/stop");
        baseline = done.id;
        remember(baseline);
        toast("Baseline saved.");
      } else {
        await api.post("/api/sessions/start", {
          name: `Baseline ${new Date().toLocaleTimeString()}`,
          condition: "healthy",
          load_desc: "recorded from the Overlay page",
        });
        toast("Recording a healthy baseline. Keep the motor healthy until you stop.");
      }
      store.health = await api.get("/api/health");
      await loadSessions();
      refresh();
    } catch (error) {
      toast(error.message, "error");
    }
  });

  async function loadSessions() {
    const sessions = await api.get("/api/sessions");
    const label = (s) => `${s.name} (${s.condition}, ${s.claim ?? "—"})`;
    baselineSelect.replaceChildren(el("option", { value: "", text: "— choose —" }), ...sessions.map((s) => el("option", { value: s.id, text: label(s) })));
    scopeSelect.replaceChildren(el("option", { value: "live", text: "Live run" }), ...sessions.map((s) => el("option", { value: s.id, text: label(s) })));
    if (!sessions.some((s) => s.id === baseline)) baseline = sessions.find((s) => s.condition === "healthy")?.id ?? null;
    baselineSelect.value = baseline ?? "";
    scopeSelect.value = scope;
    drawRecord();
  }

  function show(text) {
    empty.textContent = text ?? "";
    empty.hidden = !text;
    chart.element.hidden = table.element.hidden = !!text;
  }

  async function refresh() {
    drawRecord();
    let data;
    try {
      data = await api.get("/api/overlay", { signal, scope, ...(baseline ? { baseline } : {}) });
    } catch (error) {
      info.textContent = "";
      return show(error.message);
    }
    if (!data.baseline) return show(data.message);
    const claim = claimOf(data.claim);
    chart.setClaim(claim);
    table.setClaim(claim);
    info.textContent =
      `Baseline: ${data.baseline.name} (${data.baseline.claim}), ${data.baseline.kind} baseline from ` +
      `${data.baseline.cycles} cycle(s). Comparing: ${data.live.name}.`;
    if (data.message) return show(data.message);
    show(null);
    draw(data);
  }

  function draw(data) {
    handle.render(() => overlayOption(data));
    drawTable(data);
  }

  /** Built on demand, so the colours are read from the current theme. */
  function overlayOption(data) {
    const x = data.live.x;
    const accent = cssVar("--accent");
    const option = baseOption({ unit: data.unit, xName: "time since the start of the cycle (mm:ss)" });
    // The normal band is one polygon between the lower and upper edge (stacked areas misdraw on a value axis).
    const inside = x.map((t, i) => i).filter((i) => data.band.lo[i] !== null && data.band.hi[i] !== null);
    const bandSeries = {
      name: "Normal band",
      type: "custom",
      silent: true,
      data: [[0]],
      itemStyle: { color: accent, opacity: 0.25 },
      renderItem: (params, api) => ({
        type: "polygon",
        shape: {
          points: [
            ...inside.map((i) => api.coord([x[i], data.band.hi[i]])),
            ...[...inside].reverse().map((i) => api.coord([x[i], data.band.lo[i]])),
          ],
        },
        style: { fill: accent, opacity: 0.25 },
      }),
    };
    option.series = [
      bandSeries,
      { name: "Normal (median)", type: "line", showSymbol: false, lineStyle: { type: "dashed", color: accent }, color: accent, data: x.map((t, i) => [t, data.band.median[i]]) },
      {
        name: "Live", type: "line", showSymbol: false, lineStyle: { width: 3 }, color: cssVar("--warn"),
        data: x.map((t, i) => [t, data.live.y[i]]),
        markArea: {
          silent: true,
          itemStyle: { color: "rgba(239,68,68,0.22)" },
          data: data.deviations.map((d) => [{ xAxis: d.t_start }, { xAxis: d.t_end }]),
        },
      },
    ];
    option.legend.data = ["Normal band", "Normal (median)", "Live"];
    return option;
  }

  function drawTable(data) {
    table.body.replaceChildren(
      data.deviations.length
        ? dataTable(
            ["From", "To", "Duration (s)", "Direction", "Peak", "Band edge", "vs edge (%)"],
            data.deviations.map((d) => [clock(d.t_start), clock(d.t_end), fmt(d.duration_s, 0), d.direction, fmt(d.peak, 3), fmt(d.edge, 3), d.pct === null ? "—" : `${d.pct > 0 ? "+" : ""}${fmt(d.pct, 0)}`]),
            [2, 4, 5, 6],
          )
        : el("p", { class: "muted", text: "The live curve stays inside the normal band." }),
    );
  }

  loadSessions().then(refresh);
  const timer = setInterval(() => scope === "live" && refresh(), 5000);
  return {
    unmount() {
      clearInterval(timer);
      handle.destroy();
    },
  };
}
