/** Coordination page: cross-correlation between wrist angle and grip (Phase 8). */

import { bus, store } from "../bus.js";
import { COLORS, lineChart, setSeries } from "../components/charts.js";
import { LivePlot } from "../components/live-plot.js";
import { $, fmt } from "../util.js";

let chart = null;
let plot = null;

function render(a) {
    const c = a?.correlation;
    if (!c) { return; }
    if (!c.available) {
        $("co-lag").textContent = "—";
        $("co-r").textContent = "—";
        $("co-r0").textContent = "—";
        $("co-note").textContent = `Not available: ${c.reason}. Use an exercise where wrist and grip both move (e.g. Combined wrist + grip).`;
        if (chart) { setSeries(chart, 0, [], []); chart.update(); }
        return;
    }
    $("co-lag").textContent = `${(c.lag_s * 1000).toFixed(0)} ms`;
    $("co-r").textContent = fmt(c.r_peak, 2);
    $("co-r0").textContent = fmt(c.r_zero_lag, 2);
    $("co-window").textContent = `${c.window_s.toFixed(0)} s`;
    $("co-note").textContent = c.lag_s > 0
        ? `The grip follows the wrist movement by about ${(c.lag_s * 1000).toFixed(0)} ms in this window.`
        : `The grip changes about ${(-c.lag_s * 1000).toFixed(0)} ms before the wrist movement in this window.`;
    if (!chart || $("co-chart").offsetParent === null) { return; }
    setSeries(chart, 0, c.lags, c.r);
    chart.options.plugins.marker = { x: c.lag_s, label: `${(c.lag_s * 1000).toFixed(0)} ms`, color: COLORS.amber };
    chart.update();
}

export function init() {
    chart = lineChart($("co-chart"), {
        datasets: [{ label: "r(lag)", color: COLORS.purple, fill: false }],
        xTitle: "lag (s) — positive: grip follows wrist", yTitle: "r", yMin: -1, yMax: 1, xMin: -1, xMax: 1, legend: false,
    });
    plot = new LivePlot($("co-plot"), {
        series: [{ key: "wrist_angle_deg", color: "#22d3ee" }, { key: "grip_pct", color: "#fbbf24" }], minRange: 20,
    });
    bus.on("samples", (samples) => { for (const s of samples) { plot.push(s); } });
    bus.on("analysis", render);
    bus.on("page", (name) => { if (name === "coordination") { render(store.analysis); } });
    bus.on("clear-plots", () => plot.clear());
}
