/** Calibration page: rest calibration (gyro bias, neutral, grip rest) and max-grip calibration. */

import { api } from "../api.js";
import { bus } from "../bus.js";
import { startSimulation } from "./live.js";
import { $, fmt, setRows, showMessage } from "../util.js";

function timeOf(unix) {
    return unix ? new Date(unix * 1000).toLocaleTimeString() : "—";
}

function render(cal) {
    if (!cal) { return; }
    const progress = cal.in_progress;
    const restPct = progress && progress.kind === "rest" ? (progress.elapsed_s / progress.duration_s) * 100 : (cal.rest_calibrated ? 100 : 0);
    const gripPct = progress && progress.kind === "max_grip" ? (progress.elapsed_s / progress.duration_s) * 100 : (cal.grip_max_pct !== null ? 100 : 0);
    $("ca-rest-progress").style.width = `${restPct}%`;
    $("ca-grip-progress").style.width = `${gripPct}%`;
    $("ca-rest-tag").textContent = cal.rest_calibrated ? `done ${timeOf(cal.rest_calibrated_at)}` : "not done";
    $("ca-rest-tag").className = `tag ${cal.rest_calibrated ? "tag-ok" : ""}`;
    $("ca-grip-tag").textContent = cal.grip_max_pct !== null ? `done ${timeOf(cal.max_grip_calibrated_at)}` : "not done";
    $("ca-grip-tag").className = `tag ${cal.grip_max_pct !== null ? "tag-ok" : ""}`;
    $("ca-rest-start").disabled = Boolean(progress);
    $("ca-grip-start").disabled = Boolean(progress) || !cal.rest_calibrated;
    if (progress) {
        const target = progress.kind === "rest" ? "ca-rest-message" : "ca-grip-message";
        showMessage(target, `${progress.kind === "rest" ? "Hold still" : "Squeeze now"}… ${progress.elapsed_s.toFixed(1)} / ${progress.duration_s} s`);
    } else if (cal.message) {
        const target = cal.message.kind === "max_grip" ? "ca-grip-message" : "ca-rest-message";
        showMessage(target, cal.message.message, !cal.message.ok);
    }
    const b = cal.gyro_bias_dps || [0, 0, 0];
    setRows("ca-table", [
        ["Gyro bias x / y / z", `${b.map((v) => v.toFixed(3)).join(" / ")} °/s`],
        ["Neutral pitch / roll", `${fmt(cal.neutral_pitch_deg, 2, "°")} / ${fmt(cal.neutral_roll_deg, 2, "°")}`],
        ["Grip rest level", fmt(cal.grip_rest_pct, 2, " % of ADC")],
        ["Grip maximum", cal.grip_max_pct !== null ? fmt(cal.grip_max_pct, 2, " % of ADC") : "not calibrated"],
        ["Grip scale", cal.grip_scale === "pct_of_max_grip" ? "% of calibrated max grip" : "% of ADC above rest"],
        ["Calibrated with source", cal.source || "—"],
    ]);
}

let polling = null;

async function refresh() {
    try {
        const cal = await api.calibration();
        render(cal);
        if (!cal.in_progress && polling) { clearInterval(polling); polling = null; }
    } catch (error) { console.error(error); }
}

function startPolling() {
    if (!polling) { polling = setInterval(refresh, 200); }
}

async function start(kind, messageId) {
    try {
        render(await api.startCalibration(kind));
        startPolling();
    } catch (error) {
        showMessage(messageId, error.message, true);
    }
}

export function init() {
    $("ca-rest-start").addEventListener("click", () => start("rest", "ca-rest-message"));
    $("ca-grip-start").addEventListener("click", () => start("max_grip", "ca-grip-message"));
    $("ca-reset").addEventListener("click", async () => {
        if (!window.confirm("Reset the calibration? Angles will be relative to the sensor zero again.")) { return; }
        render(await api.resetCalibration());
    });
    $("ca-sim-rest").addEventListener("click", async () => {
        try { await startSimulation({ scenario: "rest_calibration" }); showMessage("ca-rest-message", "Simulator: rest scenario running. Now start the rest calibration."); } catch (error) { showMessage("ca-rest-message", error.message, true); }
    });
    $("ca-sim-grip").addEventListener("click", async () => {
        try { await startSimulation({ scenario: "grip_release" }); showMessage("ca-grip-message", "Simulator: grip scenario running. Start the max-grip calibration."); } catch (error) { showMessage("ca-grip-message", error.message, true); }
    });
    bus.on("analysis", (a) => { if (a.calibration && !polling) { render(a.calibration); } });
    bus.on("events", (events) => {
        if (events.some((e) => e.kind.startsWith("calibration"))) { refresh(); }
        if (events.some((e) => e.kind === "calibration_started")) { startPolling(); }
    });
    bus.on("page", (name) => { if (name === "calibration") { refresh(); } });
}
