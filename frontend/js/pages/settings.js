// Settings: data source, simulator controls (speed, mode, faults), the health model and the session form.
// The page refreshes itself every 2 s. It must never overwrite a control the user is touching.

import { el, tablePanel, dataTable, claimBadge, claimOf, NO_CLAIM, toast, fmt } from "../ui.js";

const FAULTS = [
  ["bearing_friction", "Bearing friction"],
  ["blocked_ventilation", "Blocked ventilation"],
  ["phase_imbalance", "Phase imbalance"],
  ["idle_running", "Idle running"],
  ["sensor_dropout", "Sensor dropout"],
];
const DROPOUT_FIELDS = ["vib_rms", "temp_c", "rpm", "p_w"];

/** Set a form control from the server only while the user is not using it (focused or open). */
function setIfIdle(control, value) {
  if (document.activeElement === control) return;
  if (control.value !== String(value)) control.value = value;
}

/** Replace a block's content only when `key` changed, so controls inside it are not rebuilt for nothing. */
function redrawOnChange(holder, key, build) {
  if (holder.dataset.key === key) return;
  holder.dataset.key = key;
  holder.replaceChildren(...build());
}

async function attempt(action, done) {
  try {
    await action();
    if (done) toast(done);
  } catch (error) {
    toast(error.message, "error");
  }
}

export function mount(root, { api, store }) {
  // ---- source ----
  const source = tablePanel({ title: "Data source", claim: NO_CLAIM });
  const sourceBody = el("div");
  // The port picker is built once so the 2 s refresh never closes an open drop-down.
  const portSelect = el("select", { "aria-label": "Serial port" });
  const portNote = el("span", { class: "muted", text: "" });
  async function refreshPorts() {
    try {
      const { ports } = await api.get("/api/serial/ports");
      const keep = portSelect.value || store.health?.config?.serial_port;
      portSelect.replaceChildren(...ports.map((p) => el("option", { value: p.device, text: `${p.device} — ${p.description || "serial port"}` })));
      if (!ports.length) portSelect.append(el("option", { value: "", text: "No serial port found" }));
      else if (ports.some((p) => p.device === keep)) portSelect.value = keep;
    } catch (error) {
      toast(error.message, "error");
    }
  }
  const useSerial = el("button", { class: "btn primary", type: "button", text: "Use USB serial", onclick: () => portSelect.value && attempt(() => api.post("/api/source", { source: "serial", port: portSelect.value }), `USB serial on ${portSelect.value}`) });
  const portRow = el("div", { class: "toolbar" }, portSelect, el("button", { class: "btn", type: "button", text: "Refresh ports", onclick: refreshPorts }), useSerial, portNote);
  source.body.append(sourceBody, portRow);
  refreshPorts();

  function drawSource() {
    const h = store.health;
    const config = h?.config ?? {};
    const radio = (value, label, enabled, extra, onchange) => {
      const input = el("input", { type: "radio", name: "source", disabled: !enabled, checked: h?.source === value });
      if (onchange) input.addEventListener("change", onchange);
      return el("label", { class: "toolbar" }, input, label, extra ?? "");
    };
    const serial = h?.serial;
    const link = serial ? (serial.connected ? `connected on ${serial.port}` : `waiting for ${serial.port}${serial.last_error ? ` (${serial.last_error})` : ""}`) : "";
    portNote.textContent = link;
    redrawOnChange(sourceBody, JSON.stringify([h?.source, config, serial]), () => [
      radio("simulator", "Simulator", true, "", () => attempt(() => api.post("/api/source", { source: "simulator" }), "Simulator")),
      radio("replay", "CSV replay (P5)", false),
      radio("serial", "USB serial", true, `baud ${config.serial_baud ?? "—"}`, () => portSelect.value && attempt(() => api.post("/api/source", { source: "serial", port: portSelect.value }), `USB serial on ${portSelect.value}`)),
      radio("mqtt", "MQTT (P4)", false, `host ${config.mqtt_host ?? "—"}:${config.mqtt_port ?? "—"}`),
      el("p", { class: "muted", text: "Switching starts a fresh live run and is refused while a session is recording. MQTT arrives in P4." }),
    ]);
  }

  // ---- simulator ----
  const sim = tablePanel({ title: "Simulator", claim: "Simulated" });
  const speedButtons = [1, 10, 60].map((s) => el("button", { class: "btn", type: "button", text: `×${s}`, onclick: () => attempt(() => api.post("/api/sim/speed", { speed: s }), `Speed ×${s}`) }));
  const modeSelect = el("select", {}, el("option", { value: "duty_cycle", text: "Duty cycle (start, loaded, light, stop)" }), el("option", { value: "continuous", text: "Continuous (steady loaded run)" }));
  modeSelect.addEventListener("change", () => attempt(() => api.post("/api/sim/mode", { mode: modeSelect.value }), `Mode: ${modeSelect.value}`));
  const faultRows = FAULTS.map(([type, label]) => {
    const severity = el("input", { type: "range", min: "0", max: "1", step: "0.05", value: "0.7" });
    const ramp = el("input", { type: "range", min: "0", max: "120", step: "5", value: "20" });
    const sevText = el("span", { text: "0.70" });
    const rampText = el("span", { text: "20 s" });
    severity.addEventListener("input", () => (sevText.textContent = fmt(Number(severity.value), 2)));
    ramp.addEventListener("input", () => (rampText.textContent = `${ramp.value} s`));
    const checks = type === "sensor_dropout" ? DROPOUT_FIELDS.map((f) => el("label", {}, el("input", { type: "checkbox", value: f, checked: f === "vib_rms" || f === "temp_c" }), ` ${f} `)) : [];
    const inject = el("button", { class: "btn primary", type: "button", text: "Inject", onclick: () => {
      const body = { type, severity: Number(severity.value), ramp_s: Number(ramp.value) };
      if (checks.length) body.fields = checks.map((c) => c.firstChild).filter((i) => i.checked).map((i) => i.value);
      attempt(() => api.post("/api/sim/fault", body), `${label} injected`);
    } });
    return el("div", { class: "fault-row" }, el("strong", { text: label }), el("label", {}, "Severity ", severity, sevText), el("label", {}, "Ramp ", ramp, rampText), inject, ...(checks.length ? [el("div", {}, checks)] : []));
  });
  const clear = el("button", { class: "btn", type: "button", text: "Clear all faults", onclick: () => attempt(() => api.del("/api/sim/fault"), "Faults cleared") });
  sim.body.append(
    el("div", { class: "toolbar" }, "Speed:", ...speedButtons, "Mode:", modeSelect, clear),
    ...faultRows,
    el("p", { class: "muted", text: "Severity 0 to 1 and ramp time are in simulated time. Faults apply to the simulator only." }),
  );

  // ---- health model ----
  const modelPanel = tablePanel({ title: "Health model", claim: NO_CLAIM });
  const trainSelect = el("select");
  const trainButton = el("button", { class: "btn primary", type: "button", text: "Train baseline", onclick: () =>
    attempt(async () => {
      if (!trainSelect.value) throw new Error("Choose a healthy session first. Record one below with condition = healthy.");
      drawModel(await api.post("/api/model/train", { session_id: trainSelect.value }));
    }, "Baseline trained") });
  const modelInfo = el("div");
  modelPanel.body.append(
    el("div", { class: "toolbar" }, el("label", {}, "Healthy session: ", trainSelect), trainButton),
    modelInfo,
    el("p", { class: "muted", text: "The model learns what normal looks like from one healthy session (about 5 minutes or more of steady running). Motor-state and idle limits are calibrated from that same session." }),
  );

  function drawModel(info) {
    const cal = info.calibration;
    modelPanel.setClaim(claimOf(info.card?.baseline_claim ?? null));
    const rows = [
      ["Model", info.trained ? `trained ${new Date(info.card.trained_at * 1000).toLocaleString()} from session ${info.card.baseline_session_id} (${info.card.n_windows} windows)` : "Not trained: the Overview shows “Train baseline in Settings”."],
      ["Features", info.trained ? info.card.features.join(", ") : "—"],
      ["Limits from", cal.source === "baseline" ? "the healthy baseline" : el("span", {}, "the nameplate ", el("span", { class: "unverified", text: "Unverified input" }))],
      ["Running current", `${fmt(cal.i_run_a, 2)} A (counts as running above ${fmt(cal.on_a, 2)} A)`],
      ["Running power", cal.p_run_w === null ? "—" : `${fmt(cal.p_run_w, 0)} W`],
      ["Idle limit", cal.idle_limit_w === null ? "—" : `below ${fmt(cal.idle_limit_w, 0)} W for ${fmt(cal.idle_min_s, 0)} s`],
    ];
    redrawOnChange(modelInfo, JSON.stringify(rows.map((r) => String(r[1].textContent ?? r[1]))), () => [dataTable(["", ""], rows)]);
  }

  async function refreshModel() {
    try {
      drawModel(await api.get("/api/model"));
    } catch {
      // keep what is shown
    }
  }

  // ---- sessions ----
  const form = {
    name: el("input", { type: "text", value: "Test run" }),
    condition: el("select", {}, ["healthy", "faulty", "unspecified"].map((v) => el("option", { value: v, text: v }))),
    load_desc: el("input", { type: "text" }),
    operator: el("input", { type: "text" }),
    notes: el("input", { type: "text" }),
    real_test: el("input", { type: "checkbox" }),
  };
  const sessionPanel = tablePanel({ title: "Sessions", claim: NO_CLAIM });
  const start = el("button", { class: "btn primary", type: "button", text: "Start session", onclick: () =>
    attempt(async () => {
      await api.post("/api/sessions/start", {
        name: form.name.value || "Session", condition: form.condition.value, load_desc: form.load_desc.value,
        operator: form.operator.value, notes: form.notes.value, real_test: form.real_test.checked,
      });
      await refreshSessions();
    }, "Session started") });
  const stop = el("button", { class: "btn", type: "button", text: "Stop session", onclick: () =>
    attempt(async () => { await api.post("/api/sessions/stop"); await refreshSessions(); }, "Session stopped") });
  const running = el("p", { class: "muted" });
  const list = el("div");
  sessionPanel.body.append(
    el("div", { class: "form-grid" },
      "Name", form.name, "Condition", form.condition, "Load", form.load_desc, "Operator", form.operator, "Notes", form.notes,
      "Real test", el("label", {}, form.real_test, " Eligible for the Fault Test Report and pitch numbers (does not change the label)")),
    el("div", { class: "toolbar" }, start, stop, running),
    list,
  );

  async function refreshSessions() {
    store.health = await api.get("/api/health");
    const sessions = await api.get("/api/sessions");
    drawTrainOptions(sessions);
    running.textContent = store.health.session ? `Recording: ${store.health.session.name}` : "No session is recording.";
    list.replaceChildren(
      sessions.length
        ? dataTable(
            ["Name", "Condition", "Real test", "Label", "Readings", ""],
            sessions.map((s) => [s.name, s.condition, s.real_test ? "yes" : "no", s.claim ? claimBadge(s.claim) : "—", String(s.readings), el("a", { href: `/api/sessions/${s.id}/export.csv`, text: "CSV" })]),
            [4],
          )
        : el("p", { class: "muted", text: "No sessions yet." }),
    );
  }

  function drawTrainOptions(sessions) {
    const healthy = sessions.filter((s) => s.condition === "healthy");
    const key = healthy.map((s) => s.id).join();
    if (trainSelect.dataset.key === key) return;
    const keep = trainSelect.value;
    trainSelect.dataset.key = key;
    trainSelect.replaceChildren(...healthy.map((s) => el("option", { value: s.id, text: `${s.name} (${s.claim ?? "—"}, ${s.readings} readings)` })));
    if (healthy.some((s) => s.id === keep)) trainSelect.value = keep;
  }

  root.append(el("h2", { class: "page-title", text: "Settings" }), el("div", { class: "stack" }, source.element, sim.element, modelPanel.element, sessionPanel.element));

  function drawSim() {
    const s = store.health?.simulator;
    sim.element.hidden = !s;
    if (s) setIfIdle(modeSelect, s.mode);
    speedButtons.forEach((b, i) => b.classList.toggle("active", s?.speed === [1, 10, 60][i]));
  }
  drawSource();
  drawSim();
  refreshSessions();
  refreshModel();
  const timer = setInterval(() => { drawSource(); drawSim(); refreshModel(); }, 2000);
  return { unmount: () => clearInterval(timer) };
}
