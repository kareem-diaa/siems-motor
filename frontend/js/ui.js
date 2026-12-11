// UI helpers. Every number on screen is created here and must carry a claim label (CLAUDE.md §2).

const BADGE_CLASSES = {
  Measured: "bg-emerald-700 text-white",
  Simulated: "bg-red-700 text-white",
  Projected: "bg-sky-700 text-white",
  Targeted: "bg-violet-700 text-white",
};

/** Text shown for a value that is missing. Never 0, never a guess. */
export const MISSING = "—";

/** A visible claim label. Throws when the claim is missing or unknown. */
export function claimBadge(claim) {
  if (!Object.hasOwn(BADGE_CLASSES, claim)) {
    throw new Error(`A valid claim label is required, got: ${claim}`);
  }
  const badge = document.createElement("span");
  badge.className = `rounded px-2 py-0.5 text-sm font-semibold ${BADGE_CLASSES[claim]}`;
  badge.textContent = claim;
  return badge;
}

/** One KPI. Returns { element, set(value) }; set(null) shows "—". */
export function kpiCard({ title, unit, digits, claim }) {
  const badge = claimBadge(claim);
  const element = document.createElement("section");
  element.className = "kpi rounded-lg border border-slate-700 bg-slate-800 p-4";
  element.dataset.claim = claim;

  const head = document.createElement("div");
  head.className = "flex items-center justify-between gap-2";
  const heading = document.createElement("h2");
  heading.className = "text-lg text-slate-300";
  heading.textContent = title;
  head.append(heading, badge);

  const line = document.createElement("p");
  line.className = "mt-2 whitespace-nowrap";
  const number = document.createElement("span");
  number.className = "text-5xl font-semibold tabular-nums";
  number.textContent = MISSING;
  const unitText = document.createElement("span");
  unitText.className = "ml-2 text-xl text-slate-300";
  unitText.textContent = unit;
  line.append(number, unitText);

  element.append(head, line);
  return {
    element,
    set(value) {
      number.textContent = Number.isFinite(value) ? value.toFixed(digits) : MISSING;
    },
  };
}

/** A short labelled text that contains numbers, such as a nameplate. */
export function labelledText({ text, claim }) {
  const element = document.createElement("p");
  element.className = "flex items-center gap-3 text-lg text-slate-300";
  const badge = claimBadge(claim);
  element.dataset.claim = claim;
  element.append(text, badge);
  return element;
}
