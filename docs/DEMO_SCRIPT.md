# SIEMS — 90-second live demo script + screenshot list

**Setup (before you go on stage, < 2 min):** laptop on mains power, Wi-Fi off, dashboard open at `localhost:8000`, the dark theme for the projector (switch to light if the room is bright).
Source = **replay of the recorded lab run** (amber banner) if the lab test happened, otherwise the **simulator** (red banner).
The baseline model is already trained. Report A/B is preselected. Presenter 1 talks; Presenter 2 drives the laptop.
Rehearse with a phone timer. Every on-screen number must match what you say: read it off the screen, don't memorise it.

| Time | On screen (Presenter 2 clicks) | Presenter 1 says |
|---|---|---|
| 0:00–0:12 | **Live Overview**, healthy | "This is SIEMS running on our kit. A clamp-on box on the motor's cables. No wire cutting, no production stop. Every second it reads current, voltage, power factor, speed, vibration and temperature." |
| 0:12–0:25 | Point at the badge + banner, then the Health Score at ~95 | "The badge always says where the data comes from. This is our recorded SUTech lab run *(or: the simulator, so the red banner is on)*. We never mix real and simulated numbers. The health score is about 95: the motor matches its own normal behaviour." |
| 0:25–0:42 | **Overlay** page: healthy cycle inside the band → switch to the faulty run | "SIEMS first learns each motor's normal cycle, the grey band. Then it compares the live curve against it. Here's the same motor with a dry bearing, at the same load." |
| 0:42–0:58 | Back to **Overview**: the gauge falls into Watch/Alert; contributors panel | "The score drops to about [read value]. It tells the technician *why*: vibration up [x] %, temperature up [y] degrees. That's consistent with bearing friction. The alert comes days before a breakdown, not after." |
| 0:58–1:14 | **Energy, Cost & CO₂**: idle and waste cards, then the Projected factory panel | "It also counts wasted energy, like a motor left running with no load. Here it's [z] kWh and [EGP] in this test. On a real 55-kilowatt compressor, our Week 3 model projects 23,100 kWh, EGP 58,905 and 9.5 tonnes of CO₂ saved per year at 10 % savings, a projection we will confirm in the pilot." |
| 1:14–1:30 | **Fault Test Report** → Ctrl+P preview | "And this is the one-page report a maintenance manager gets: healthy versus faulty, side by side, exportable as PDF. Low-cost hardware, explainable AI, and a path to EcoStruxure as the factory grows. That's how SIEMS works." |

**Never say:** "accurate", "proven in a factory", "predicts failures with X %". Say "consistent with", "in our lab test", "projected".
**If the lab test did not happen:** keep the simulator, keep the red banner, and say: "This is simulated data from our motor model; our lab test is scheduled for [date]." Judges respect that more than a hidden simulation.
**If the laptop fails:** switch to the screenshots below (keep them as the last slides of the deck).

---

## 8 screenshots for slides 4–6 and the appendix

Take them in screenshot mode (`/?screenshot=1&page=…`), 1920×1080, the same theme as the deck. Keep the claim badge and the source badge visible in every shot: the labels *are* the credibility.

| # | Page / state | Use on | Claim visible |
|---|---|---|---|
| 1 | **Live Overview, healthy**: all KPIs and the Health Score ~95, source badge | Slide 6 (design works): hero image | Measured (lab) or Simulated |
| 2 | **Overlay, healthy cycle inside the baseline band** | Slide 6: "learns each motor's normal" | same as #1 |
| 3 | **Overlay, faulty run leaving the band**, deviation table visible | Slide 6: "detects the fault" | Measured / Simulated |
| 4 | **Overview, fault state**: low gauge + top-3 contributors with "consistent with bearing friction" | Slide 6: explainable AI | Measured / Simulated |
| 5 | **Fault Test Report**: healthy vs faulty table + overlay (top half of the PDF) | Slide 5 ("Have you already done tests?") / Slide 6 | Measured (only if the lab test happened) |
| 6 | **Energy, Cost & CO₂**: session kWh/EGP/kgCO₂ + idle waste, next to the **Projected factory panel** (231,000 kWh baseline → 23,100 kWh / EGP 58,905 / 9.49 tCO₂e at 10 %) | Slide 4 (impact) / Slide 5 (business) | Measured/Simulated + Projected, in **separate** cards |
| 7 | **Alerts timeline** with 2–3 explained alerts (bearing, idle, imbalance from the simulator) | Appendix: alert logic | Simulated (say so) |
| 8 | **Settings**: data sources (Simulator / Replay / USB / MQTT) + simulator fault panel + motor profile | Appendix: architecture, "works offline, no cloud" | — |

Note: the official pitch template's slides 4–6 are Market Analysis, Business Model ("Have you already done tests?") and Competition. If your deck keeps that order, #5 and #6 fit slide 5, and the "design can work" slide is wherever you put the demo. Adjust the slide numbers once the deck order is final.
