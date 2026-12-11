// ECharts helpers (ECharts is the global `echarts` from vendor/echarts.min.js).

import { clock } from "./ui.js";
import { THEME_EVENT } from "./theme.js";

export function cssVar(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

/**
 * Create a chart in a container that resizes with it. Returns { chart, render, destroy }.
 * Draw with render(() => option): the function is called again when the theme changes, so every
 * colour (read with cssVar inside it) follows the theme at once.
 */
export function makeChart(container) {
  const chart = echarts.init(container);
  const observer = new ResizeObserver(() => chart.resize());
  observer.observe(container);
  let build = null;
  const redraw = () => build && chart.setOption(build(), true);
  window.addEventListener(THEME_EVENT, redraw);
  return {
    chart,
    render(buildOption) {
      build = buildOption;
      redraw();
    },
    destroy() {
      window.removeEventListener(THEME_EVENT, redraw);
      observer.disconnect();
      chart.dispose();
    },
  };
}

/** Options shared by all charts, in the colours of the current theme. */
export function baseOption({ unit = "", xName = "" } = {}) {
  const text = cssVar("--muted");
  const line = cssVar("--line");
  return {
    animation: false,
    textStyle: { color: text, fontSize: 14 },
    grid: { left: 70, right: 24, top: 36, bottom: 48 },
    tooltip: { trigger: "axis", valueFormatter: (v) => (Number.isFinite(v) ? `${v.toFixed(3)} ${unit}` : "—") },
    legend: { textStyle: { color: text }, top: 0 },
    xAxis: {
      type: "value",
      name: xName,
      nameLocation: "middle",
      nameGap: 30,
      scale: true,
      axisLabel: { color: text, formatter: (v) => clock(v) },
      splitLine: { lineStyle: { color: line } },
    },
    yAxis: {
      type: "value",
      name: unit,
      scale: true,
      axisLabel: { color: text },
      splitLine: { lineStyle: { color: line } },
    },
  };
}

/** Download a chart as a PNG file. */
export function downloadPng(chart, filename) {
  const link = document.createElement("a");
  link.href = chart.getDataURL({ pixelRatio: 2, backgroundColor: cssVar("--panel") });
  link.download = filename;
  link.click();
}
