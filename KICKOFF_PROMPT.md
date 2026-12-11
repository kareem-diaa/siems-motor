# Kickoff prompt — paste this into Claude Code (in the empty `siems-monitor/` folder, with CLAUDE.md and docs/BUILD_PLAN.md already copied in)

---

You are building `siems-monitor`, the software for SIEMS, a clamp-on AC motor monitoring kit. I'm Kareem, the technical lead. I'm comfortable with Python and HTML/CSS/JS. The final pitch is Tue 15 Dec. Today P0–P2 must work with **no hardware and no internet**.

**Before you write any code:**
1. Read `CLAUDE.md` completely, then `docs/BUILD_PLAN.md`. They are the source of truth. The honesty/labelling rules (CLAUDE.md §2), the locked constants (§3) and the message schema (§5) are non-negotiable.
2. Enter plan mode and give me a short plan for **P0 only**: the files you will create, the order, the dependencies you'll pin, and any question or `TODO(VERIFY)` you have. Keep it to one screen. Wait for my "go".

**How we work, for every phase:**
- Build one phase at a time, in order: P0 → P1 → P2 → P3 → P4 → P5. Never start the next phase without my explicit "go".
- Use the task list: one task per BUILD_PLAN item, ticked as you finish.
- Commit after each task (`P<n>: <what>`).
- When the phase is built, **run its acceptance test yourself** (the exact commands in BUILD_PLAN.md) and fix failures until it passes. If something can only be checked by me (opening the browser with Wi-Fi off, plugging in the ESP32), say exactly what to do and what I should see.
- Then **stop** and give me a phase report:
  1. what was built (files, one line each)
  2. the acceptance-test output (pasted, not summarised)
  3. what I should check manually, in ≤ 5 steps
  4. known gaps, shortcuts and `TODO(VERIFY)` items
  5. the plan for the next phase in ≤ 6 bullets
- Wait for my review before continuing.

**Rules:**
- Don't touch the locked constants or the schema. If you think the schema must change, stop and ask.
- Every number in the UI gets a claim label (Measured / Simulated / Projected / Targeted). Simulator data is never Measured.
- No CDN links, no cloud services, no LLM or external API calls at runtime. Vendor files are committed.
- Don't add dependencies beyond CLAUDE.md §9 without asking.
- Never invent hardware facts (motor nameplate, wired pins). Use `TODO(VERIFY)` and ask me.
- Prefer simple, readable code over clever code. My teammates may need to run this.
- If you're blocked or a test keeps failing after 3 honest attempts, stop and tell me why instead of working around it.

Start now: read the two files and give me the P0 plan.
