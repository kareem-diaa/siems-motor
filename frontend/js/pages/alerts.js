// Alerts (plain): a timeline of what was flagged, with acknowledge buttons.

import { el, tablePanel, dataTable, claimBadge, claimOf, clock, toast } from "../ui.js";
import { liveClaim } from "../store.js";

export function mount(root, { api, store }) {
  let filter = null;
  const chips = el("div", { class: "toolbar" });
  const panel = tablePanel({ title: "Timeline", claim: claimOf(null) });
  root.append(el("h2", { class: "page-title", text: "Alerts" }), chips, panel.element);

  async function refresh() {
    let data;
    try {
      data = await api.get("/api/alerts");
    } catch {
      return;
    }
    panel.setClaim(claimOf(liveClaim() ?? store.health?.claim));
    const types = [...new Set(data.alerts.map((a) => a.type))];
    chips.replaceChildren(
      el("span", { text: "Filter:" }),
      ...[null, ...types].map((type) =>
        el("button", { class: `btn chip${filter === type ? " active" : ""}`, type: "button", text: type ?? "all", onclick: () => { filter = type; refresh(); } }),
      ),
    );
    const shown = data.alerts.filter((a) => !filter || a.type === filter).reverse();
    if (!shown.length) return panel.body.replaceChildren(el("p", { class: "empty", text: "No alerts in this run." }));
    const rows = shown.map((a) => [
      clock(a.started - data.t0),
      a.ended === null ? "open" : clock(a.ended - data.t0),
      a.type,
      el("span", { class: `sev-${a.severity}`, text: a.severity }),
      a.explanation,
      claimBadge(a.claim),
      a.acknowledged
        ? "seen"
        : el("button", { class: "btn", type: "button", text: "Acknowledge", onclick: async () => {
            try { await api.post(`/api/alerts/${a.id}/ack`); refresh(); } catch (e) { toast(e.message, "error"); }
          } }),
    ]);
    panel.body.replaceChildren(dataTable(["Start (mm:ss)", "End", "Type", "Severity", "What happened", "Label", ""], rows));
  }

  refresh();
  const timer = setInterval(refresh, 2000);
  return { unmount: () => clearInterval(timer) };
}
