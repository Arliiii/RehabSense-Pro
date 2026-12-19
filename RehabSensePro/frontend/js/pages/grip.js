/** Grip page: relative grip over time, grip meter, grip repetitions. */

import { bus } from "../bus.js";
import { LivePlot } from "../components/live-plot.js";
import { $, fmt, setRows } from "../util.js";

let plot = null;

function renderAnalysis(a) {
    const cal = a.calibration || {};
    const calibrated = cal.grip_scale === "pct_of_max_grip";
    $("gr-scale").textContent = calibrated ? "scale: % of calibrated max grip" : "scale: % of ADC full scale above rest (max grip not calibrated)";
    const reps = (a.repetitions?.last || []).filter((r) => r.kind === "grip");
    const last = reps[reps.length - 1];
    setRows("gr-table", [
        ["Peak (since reset)", fmt(a.grip?.peak_pct, 1, " %")],
        ["Grip repetitions", `${a.repetitions?.grip ?? 0}`],
        ["Last repetition peak", last ? `${last.peak_value.toFixed(1)} %` : "—"],
        ["Last hold at peak", last ? fmt(last.hold_s, 2, " s") : "—"],
        ["Last rise / release", last ? `${fmt(last.rise_time_s, 2, " s")} / ${fmt(last.release_time_s, 2, " s")}` : "—"],
        ["Rest level (calibrated)", fmt(cal.grip_rest_pct, 1, " % ADC")],
        ["Max grip (calibrated)", calibrated ? fmt(cal.grip_max_pct, 1, " % ADC") : "not calibrated"],
    ]);
    $("gr-reps-table").querySelector("tbody").innerHTML = reps.length ? reps.slice().reverse().map((r) => `<tr>
        <td>${r.index}</td><td>${r.peak_value.toFixed(1)} %</td><td>${r.duration_s.toFixed(2)} s</td>
        <td>${fmt(r.hold_s, 2, " s")}</td><td>${fmt(r.rise_time_s, 2, " s")}</td><td>${fmt(r.release_time_s, 2, " s")}</td></tr>`).join("")
        : '<tr><td colspan="6" class="muted">No grip repetitions yet (threshold 15 % / 8 %, minimum peak 20 %).</td></tr>';
}

export function init() {
    plot = new LivePlot($("gr-plot"), {
        series: [{ key: "fsr_pct", color: "#64748b" }, { key: "grip_pct", color: "#fbbf24" }], yMin: 0, yMax: 100,
    });
    bus.on("samples", (samples) => {
        for (const s of samples) { plot.push(s); }
        const last = samples[samples.length - 1];
        if (last && $("gr-meter").offsetParent !== null) {
            const v = Math.max(0, Math.min(100, last.grip_pct));
            $("gr-meter").style.width = `${v}%`;
            $("gr-meter-text").textContent = `${last.grip_pct.toFixed(1)} %`;
        }
    });
    bus.on("analysis", renderAnalysis);
    bus.on("clear-plots", () => plot.clear());
}
