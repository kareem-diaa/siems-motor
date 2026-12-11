// Fault Test Report (skeleton): compares two recorded sessions on LOADED readings.
// Health score, classifier and PNG/PDF export arrive in P2 and P5.

import { el, tablePanel, dataTable, claimOf, NO_CLAIM, fmt } from "../ui.js";

export function mount(root, { api }) {
  const a = el("select");
  const b = el("select");
  const result = tablePanel({ title: "Healthy vs faulty (loaded readings only)", claim: NO_CLAIM });
  const meta = tablePanel({ title: "The two sessions", claim: NO_CLAIM });
  const later = tablePanel({ title: "Health score, fault classifier, PDF and PNG export", claim: NO_CLAIM });
  later.body.append(el("p", { class: "muted", text: "Needs the P2 model and P5 export. Not built yet." }));
  root.append(
    el("h2", { class: "page-title", text: "Fault Test Report" }),
    el("div", { class: "toolbar" }, el("label", {}, "A (healthy): ", a), el("label", {}, "B (faulty): ", b)),
    el("div", { class: "stack" }, meta.element, result.element, later.element),
  );

  async function load() {
    const sessions = await api.get("/api/sessions");
    const options = () => sessions.map((s) => el("option", { value: s.id, text: `${s.name} (${s.condition})` }));
    a.replaceChildren(...options());
    b.replaceChildren(...options());
    a.value = sessions.find((s) => s.condition === "healthy")?.id ?? sessions.at(-1)?.id ?? "";
    b.value = sessions.find((s) => s.condition === "faulty")?.id ?? sessions[0]?.id ?? "";
    if (sessions.length < 2) {
      result.body.replaceChildren(el("p", { class: "empty", text: "Record at least two sessions (one healthy, one faulty) in Settings." }));
      return;
    }
    compare();
  }

  async function compare() {
    if (!a.value || !b.value) return;
    let data;
    try {
      data = await api.get("/api/compare", { a: a.value, b: b.value });
    } catch (error) {
      result.body.replaceChildren(el("p", { class: "empty", text: error.message }));
      return;
    }
    const claim = claimOf(data.claim);
    result.setClaim(claim);
    meta.setClaim(claim);
    const row = (label, s) => [label, s.name, s.session?.condition ?? "—", s.session?.real_test ? "yes" : "no", s.claim ?? "—", fmt(s.n_loaded, 0)];
    meta.body.replaceChildren(
      dataTable(["", "Session", "Condition", "Real test", "Label", "Loaded readings"], [row("A", data.a), row("B", data.b)], [5]),
      el("p", { class: "muted", text: "Only sessions marked as real tests count for pitch numbers." }),
    );
    result.body.replaceChildren(
      dataTable(
        ["Feature", "A mean ± std", "B mean ± std", "Change B vs A"],
        data.rows.map((r) => [
          `${r.label} (${r.unit || "-"})`,
          r.a_mean === null ? "—" : `${fmt(r.a_mean, 3)} ± ${fmt(r.a_std, 3)}`,
          r.b_mean === null ? "—" : `${fmt(r.b_mean, 3)} ± ${fmt(r.b_std, 3)}`,
          r.pct === null ? "—" : `${r.pct > 0 ? "+" : ""}${fmt(r.pct, 0)} %`,
        ]),
        [1, 2, 3],
      ),
    );
  }

  a.addEventListener("change", compare);
  b.addEventListener("change", compare);
  load();
  return null;
}
