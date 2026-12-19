/** Wrist & ROM page: fused vs accelerometer angle, ROM gauge, repetitions, smoothness, stability. */

import { api } from "../api.js";
import { bus } from "../bus.js";
import { LivePlot } from "../components/live-plot.js";
import { RomGauge } from "../components/rom-gauge.js";
import { $, fmt, setRows } from "../util.js";

const plots = {};
let gauge = null;
let lastAngle = null;
let lastRom = {};

function renderAnalysis(a) {
    const rom = a.rom || {};
    lastRom = rom;
    setRows("wr-rom-table", [
        ["Max flexion", fmt(rom.max_flexion_deg, 1, "°")],
        ["Max extension", fmt(rom.max_extension_deg, 1, "°")],
        ["Total arc", fmt(rom.total_arc_deg, 1, "°")],
        ["Flexion / extension reps", `${a.repetitions?.flexion ?? 0} / ${a.repetitions?.extension ?? 0}`],
        ["Analysed time", `${fmt(a.elapsed_s, 0, " s")}`],
    ]);
    const st = a.stability || {};
    const away = st.away_from_neutral || {};
    setRows("wr-quality-table", [
        ["SPARC (mean of movements)", fmt(a.smoothness?.sparc_mean, 2)],
        ["SPARC (last movement)", fmt(a.smoothness?.sparc_last, 2)],
        ["Velocity peaks per repetition", fmt(a.smoothness?.velocity_peaks_mean, 1)],
        ["Holds in last window", `${st.holds ?? "—"} (${fmt(st.hold_time_s, 1, " s")})`],
        ["Hold angle SD", fmt(st.angle_sd_deg, 2, "°")],
        ["Hold velocity RMS", fmt(st.velocity_rms_dps, 2, " °/s")],
        ["Hold SD away from neutral", fmt(away.angle_sd_deg, 2, "°")],
    ]);
    const reps = (a.repetitions?.last || []).filter((r) => r.kind !== "grip").slice().reverse();
    $("wr-reps-table").querySelector("tbody").innerHTML = reps.length ? reps.map((r) => `<tr>
        <td>${r.index}</td><td><span class="tag ${r.kind === "flexion" ? "tag-flex" : "tag-ext"}">${r.kind}</span></td>
        <td>${r.peak_value.toFixed(1)}°</td><td>${r.duration_s.toFixed(2)} s</td>
        <td>${r.peak_velocity.toFixed(0)} °/s</td><td>${fmt(r.sparc, 2)}</td><td>${fmt(r.hold_s, 2, " s")}</td></tr>`).join("")
        : '<tr><td colspan="7" class="muted">No repetitions yet. Move the wrist beyond ±15°.</td></tr>';
}

export function init() {
    plots.angle = new LivePlot($("wr-plot-angle"), {
        series: [{ key: "pitch_deg", color: "#64748b" }, { key: "wrist_angle_deg", color: "#22d3ee" }],
        yMin: -60, yMax: 60,
    });
    plots.vel = new LivePlot($("wr-plot-vel"), { series: [{ key: "wrist_velocity_dps", color: "#3b82f6" }], minRange: 20 });
    gauge = new RomGauge($("wr-gauge"));
    bus.on("samples", (samples) => {
        for (const s of samples) { plots.angle.push(s); plots.vel.push(s); }
        const last = samples[samples.length - 1];
        if (last) { lastAngle = last.wrist_angle_deg; }
    });
    setInterval(() => {
        if ($("wr-gauge").offsetParent !== null) {
            gauge.update(lastAngle, lastRom.max_flexion_deg ?? null, lastRom.max_extension_deg ?? null);
        }
    }, 100);
    bus.on("analysis", renderAnalysis);
    bus.on("clear-plots", () => Object.values(plots).forEach((p) => p.clear()));
    $("wr-reset").addEventListener("click", async () => {
        try { renderAnalysis(await api.resetAnalysis()); } catch (error) { window.alert(error.message); }
    });
}
