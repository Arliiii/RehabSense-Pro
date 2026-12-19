/** Overview page: key live numbers, angle/grip plots, small 3D hand, session state, events. */

import { bus, store } from "../bus.js";
import { LivePlot } from "../components/live-plot.js";
import { HandView } from "../components/hand3d.js";
import { $, escapeHtml, fmt } from "../util.js";
import { renderEvent } from "../events.js";

let hand = null;
const plots = {};

function renderAnalysis(a) {
    const rom = a.rom || {};
    $("ov-arc").textContent = fmt(rom.total_arc_deg, 1);
    $("ov-arc-hint").textContent = `flexion ${fmt(rom.max_flexion_deg, 1, "°")} · extension ${fmt(rom.max_extension_deg, 1, "°")}`;
    const r = a.repetitions || {};
    $("ov-reps").textContent = `${r.flexion ?? 0} / ${r.extension ?? 0} / ${r.grip ?? 0}`;
    $("ov-grip-hint").textContent = `peak ${fmt(a.grip?.peak_pct, 1, " %")}`;
    $("ov-sparc").textContent = fmt(a.smoothness?.sparc_mean, 2);
    $("ov-hold").textContent = fmt(a.stability?.angle_sd_deg, 2);
    $("ov-hold-hint").textContent = a.stability ? `${a.stability.holds} hold(s) in last ${a.window_s} s` : "angle variability during holds";
    const band = a.spectrum?.band;
    if (band && band.distinct_peak) {
        $("ov-osc").textContent = `${band.peak_hz.toFixed(2)} Hz`;
        $("ov-osc-hint").textContent = `amplitude ${fmt(band.angle_amplitude_deg, 2, "°")}`;
    } else {
        $("ov-osc").textContent = "none";
        $("ov-osc-hint").textContent = band ? `no distinct peak ${band.low_hz}–${band.high_hz} Hz` : "needs 2.6 s of data";
    }
    const c = a.correlation;
    if (c && c.available) {
        $("ov-lag").textContent = `${(c.lag_s * 1000).toFixed(0)} ms`;
        $("ov-lag-hint").textContent = `r = ${c.r_peak.toFixed(2)}`;
    } else {
        $("ov-lag").textContent = "—";
        $("ov-lag-hint").textContent = c ? "signals do not vary enough" : "cross-correlation peak";
    }
    const cal = a.calibration || {};
    $("ov-angle-hint").textContent = cal.rest_calibrated ? "relative to calibrated neutral" : "not calibrated (sensor zero)";
    renderChecklist();
}

function renderChecklist(session) {
    const status = store.status;
    const cal = store.analysis?.calibration;
    const items = [
        [Boolean(status && status.running), "Data source streaming", "#live"],
        [Boolean(cal && cal.rest_calibrated), "Rest calibration done", "#calibration"],
        [Boolean(cal && cal.grip_max_pct !== null && cal.grip_max_pct !== undefined), "Max grip calibrated (optional)", "#calibration"],
        [Boolean(session ? session.active : overviewSession.active), "Session recording", "#sessions"],
    ];
    $("ov-checklist").innerHTML = items.map(([ok, label, href]) =>
        `<a href="${href}" class="${ok ? "ok" : ""}"><span>${ok ? "✓" : "○"}</span>${escapeHtml(label)}</a>`).join("");
}

const overviewSession = { active: false };

export function init() {
    plots.angle = new LivePlot($("ov-plot-angle"), {
        series: [{ key: "wrist_angle_deg", color: "#22d3ee" }], yMin: -60, yMax: 60,
    });
    plots.grip = new LivePlot($("ov-plot-grip"), {
        series: [{ key: "grip_pct", color: "#fbbf24" }], yMin: 0, yMax: 100,
    });
    try {
        hand = new HandView($("ov-hand"), { showAxes: false, interactive: true });
    } catch (error) {
        $("ov-hand").innerHTML = `<p class="muted small">3D view not available: ${escapeHtml(error.message)}</p>`;
    }

    bus.on("samples", (samples) => {
        for (const s of samples) { plots.angle.push(s); plots.grip.push(s); }
        const last = samples[samples.length - 1];
        if (!last) { return; }
        $("ov-angle").textContent = last.wrist_angle_deg.toFixed(1);
        $("ov-grip").textContent = last.grip_pct.toFixed(1);
        if (hand) { hand.setPose(last.wrist_angle_deg, last.roll_fused_deg, last.grip_pct); }
    });
    bus.on("analysis", renderAnalysis);
    bus.on("status", () => renderChecklist());
    bus.on("events", (events) => {
        for (const e of events) { renderEvent("ov-events", e); }
        if (events.some((e) => e.kind === "reset")) { Object.values(plots).forEach((p) => p.clear()); }
    });
    bus.on("session", (s) => {
        overviewSession.active = s.active;
        $("ov-session").textContent = s.active
            ? `Session #${s.session_id} · subject ${s.subject_code}\n${s.exercise} · ${Math.floor(s.elapsed_s)} s`
            : "No session running";
        renderChecklist(s);
    });
    renderChecklist();
}
