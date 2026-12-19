/**
 * Live Signals page: stream statistics, live plots, data-source controls
 * (simulation / replay / hardware), recording, real-time link statistics,
 * latest sample, device log and rejected packets.
 */

import { api } from "../api.js";
import { bus, store } from "../bus.js";
import { LivePlot } from "../components/live-plot.js";
import { renderEvent } from "../events.js";
import { $, escapeHtml, fmt, formatBytes, formatDuration, setRows, showMessage } from "../util.js";

const LATEST_TABLE_INTERVAL_MS = 250;
const plots = {};
let latest = null;
let mode = "simulation";

// ------------------------------------------------------------------ status
function renderStatus(status) {
    const seq = status.sequence;
    const src = status.source;
    const link = $("stat-link");
    const linkClass = { streaming: "ok", waiting: "warn", stalled: "warn", error: "error", finished: "info" }[status.link_state] || "";
    link.textContent = status.link_state.charAt(0).toUpperCase() + status.link_state.slice(1);
    link.className = `stat-value ${linkClass}`;
    let hint = "No source";
    if (src && src.name === "replay") {
        hint = `replay · ${src.speed}× · ${src.progress_pct.toFixed(0)} %${src.loop ? " · loop" : ""}`;
    } else if (src && src.name === "hardware") {
        hint = `hardware · ${src.transport === "wifi" ? "WiFi " : ""}${src.port} · ${src.connected ? "connected" : "disconnected"}`;
    } else if (src) {
        hint = `${src.name}${src.scenario ? " · " + src.scenario : ""}${src.seed !== undefined ? " · seed " + src.seed : ""}`;
    }
    $("stat-link-hint").textContent = status.last_error || (src && src.last_error) || hint;
    $("replay-progress").style.width = src && src.name === "replay" ? `${src.progress_pct}%` : "0";

    $("stat-rate").textContent = status.effective_rate_hz.toFixed(1);
    $("stat-target").textContent = status.target_rate_hz;
    $("stat-quality").textContent = seq.link_quality_pct.toFixed(1);
    $("stat-quality-hint").textContent = `segment ${seq.segment} · resets ${seq.resets} · timing warn ${seq.timing_warnings}`;
    $("stat-packets").textContent = seq.accepted.toLocaleString("en-US");
    $("stat-packets-hint").textContent = `lost ${seq.lost} · corrupt ${status.parse_errors_total} · dup ${seq.duplicates}`;

    if (status.recent_errors.length) {
        $("error-log").innerHTML = status.recent_errors.slice().reverse()
            .map((e) => `<li class="error">${escapeHtml(e.code)}: ${escapeHtml(e.line)}</li>`).join("");
    } else {
        $("error-log").innerHTML = '<li class="muted">None</li>';
    }
    if (status.last_sample) { latest = status.last_sample; }
    $("link-clients").textContent = status.clients;
    $("live-hw-summary").textContent = src && src.name === "hardware"
        ? `${src.port} · ${src.connected ? "connected" : "disconnected"} · ${formatBytes(src.bytes_received)} received`
        : "Not connected";
    renderRecordingStatus(status.recording);
}

function renderRecordingStatus(rec) {
    if (!rec) { return; }
    $("rec-indicator").classList.toggle("hidden", !rec.active);
    $("btn-record").disabled = rec.active;
    $("btn-record-stop").disabled = !rec.active;
    if (rec.active) {
        $("rec-stats").textContent =
            `${rec.id}\n${formatDuration(rec.elapsed_s)} · ${rec.entries.toLocaleString("en-US")} lines · ${formatBytes(rec.size_bytes)}`;
    } else if (rec.last && rec.last.id) {
        $("rec-stats").textContent = `Last saved: ${rec.last.id}`;
    } else {
        $("rec-stats").textContent = "Not recording";
    }
}

function renderLatestTable() {
    const s = latest;
    if (!s || $("latest-table").offsetParent === null) { return; }
    setRows("latest-table", [
        ["t (device)", `${s.t.toFixed(2)} s`],
        ["sequence", s.sequence],
        ["wrist angle (fused)", `${s.wrist_angle_deg.toFixed(2)}°`],
        ["wrist angular velocity", `${s.wrist_velocity_dps.toFixed(1)} °/s`],
        ["roll (fused)", `${s.roll_fused_deg.toFixed(2)}°`],
        ["accel x / y / z", `${s.accel_x.toFixed(2)} / ${s.accel_y.toFixed(2)} / ${s.accel_z.toFixed(2)} m/s²`],
        ["|accel|", `${s.accel_magnitude.toFixed(2)} m/s²`],
        ["gyro x / y / z", `${s.gyro_x.toFixed(1)} / ${s.gyro_y.toFixed(1)} / ${s.gyro_z.toFixed(1)} °/s`],
        ["accel tilt roll / pitch", `${s.roll_deg.toFixed(1)}° / ${s.pitch_deg.toFixed(1)}°`],
        ["fsr_raw", `${s.fsr_raw} (${s.fsr_pct.toFixed(1)} % of full scale)`],
        ["grip (relative)", `${s.grip_pct.toFixed(1)} %`],
    ]);
}

function renderLinkStats(stats) {
    $("link-client").textContent = stats.clientId ? `client #${stats.clientId}` : "WebSocket";
    $("link-rtt").textContent = fmt(stats.rttMs, 1, " ms");
    $("link-server").textContent = fmt(stats.serverLatencyMs, 1, " ms");
    $("link-mps").textContent = stats.connected ? `${stats.messagesPerSecond}` : "—";
    $("link-kbps").textContent = stats.connected ? `${stats.kbPerSecond.toFixed(1)} KB/s` : "—";
    $("link-sps").textContent = stats.connected ? `${stats.samplesPerSecond}` : "—";
    $("link-lost").textContent = `${stats.lostMessages}`;
    $("link-lost").className = stats.lostMessages ? "warn" : "";
    $("link-reconnects").textContent = `${stats.reconnects}`;
}

// ------------------------------------------------------------------ controls
const num = (id) => Number.parseFloat($(id).value);

function readControls() {
    return {
        mode: "simulation",
        scenario: $("ctl-scenario").value,
        seed: Number.parseInt($("ctl-seed").value, 10) || 0,
        speed: num("ctl-speed"),
        grip_intensity: num("ctl-grip"),
        tremor_enabled: $("ctl-tremor").checked,
        tremor_frequency_hz: num("ctl-tremor-freq"),
        tremor_amplitude_deg: num("ctl-tremor-amp"),
        flexion_deg: num("ctl-flexion"),
        extension_deg: num("ctl-extension"),
        hold_time_s: num("ctl-hold"),
        noise_scale: num("ctl-noise"),
    };
}

export function selectMode(newMode) {
    mode = newMode;
    document.querySelectorAll(".segmented button[data-mode]").forEach((b) => {
        b.classList.toggle("active", b.dataset.mode === mode);
    });
    for (const m of ["simulation", "replay", "hardware"]) {
        $(`panel-${m}`).classList.toggle("hidden", mode !== m);
    }
}

function updateScenarioDescription() {
    const s = store.scenarios.find((x) => x.key === $("ctl-scenario").value);
    $("ctl-scenario-desc").textContent = s ? s.description : "";
}

function updateRecordingDescription() {
    const r = store.recordings.find((x) => x.id === $("ctl-recording").value);
    $("ctl-recording-desc").textContent = r
        ? `${r.source.name}${r.scenario ? " · " + r.scenario : ""} · ${r.duration_s.toFixed(1)} s · ${r.entries.toLocaleString("en-US")} lines${r.is_simulated ? " · simulated" : ""}`
        : "Record a stream or generate a dataset first.";
}

function clearPlots() {
    Object.values(plots).forEach((p) => p.clear());
    bus.emit("clear-plots");
}

export async function startSimulation(overrides = {}) {
    clearPlots();
    const status = await api.start({ ...readControls(), ...overrides });
    bus.emit("status", status);
    if (overrides.scenario) {
        $("ctl-scenario").value = overrides.scenario;
        updateScenarioDescription();
    }
    return status;
}

export async function startReplay(id) {
    try {
        clearPlots();
        selectMode("replay");
        $("ctl-recording").value = id;
        updateRecordingDescription();
        const status = await api.start({
            mode: "replay", recording_id: id,
            replay_speed: num("ctl-replay-speed"), loop: $("ctl-loop").checked,
        });
        bus.emit("status", status);
        showMessage("ctl-message", `Replaying ${id}.`);
    } catch (error) {
        showMessage("ctl-message", error.message, true);
    }
}

function bindControls() {
    $("ctl-speed").addEventListener("input", (e) => { $("ctl-speed-val").textContent = `${Number(e.target.value).toFixed(1)}×`; });
    $("ctl-grip").addEventListener("input", (e) => { $("ctl-grip-val").textContent = `${Math.round(Number(e.target.value) * 100)} %`; });
    $("ctl-scenario").addEventListener("change", () => {
        updateScenarioDescription();
        $("ctl-tremor").checked = $("ctl-scenario").value === "tremor_like_oscillation";
    });
    $("btn-start").addEventListener("click", async () => {
        try {
            $("btn-start").disabled = true;
            await startSimulation();
            showMessage("ctl-message", "Simulation started.");
        } catch (error) {
            showMessage("ctl-message", error.message, true);
        } finally {
            $("btn-start").disabled = false;
        }
    });
    document.querySelectorAll(".btn-stop").forEach((button) => {
        button.addEventListener("click", async () => {
            try {
                bus.emit("status", await api.stop());
                showMessage("ctl-message", "Acquisition stopped.");
            } catch (error) {
                showMessage("ctl-message", error.message, true);
            }
        });
    });
    document.querySelectorAll(".segmented button[data-mode]").forEach((button) => {
        button.addEventListener("click", () => selectMode(button.dataset.mode));
    });
    $("ctl-recording").addEventListener("change", updateRecordingDescription);
    $("btn-replay").addEventListener("click", async () => {
        const id = $("ctl-recording").value;
        if (!id) { showMessage("ctl-message", "No recording selected.", true); return; }
        await startReplay(id);
    });
    $("btn-record").addEventListener("click", async () => {
        try {
            renderRecordingStatus(await api.startRecording($("rec-label").value.trim()));
            showMessage("rec-message", "Recording…");
        } catch (error) {
            showMessage("rec-message", error.message, true);
        }
    });
    $("btn-record-stop").addEventListener("click", async () => {
        try {
            renderRecordingStatus(await api.stopRecording());
            showMessage("rec-message", "Recording saved.");
            bus.emit("recordings-changed");
        } catch (error) {
            showMessage("rec-message", error.message, true);
        }
    });
}

export function init({ socket }) {
    plots.tilt = new LivePlot($("plot-tilt"), {
        series: [{ key: "pitch_deg", color: "#64748b" }, { key: "wrist_angle_deg", color: "#22d3ee" }],
        yMin: -60, yMax: 60,
    });
    plots.gyro = new LivePlot($("plot-gyro"), {
        series: [{ key: "gyro_x", color: "#f472b6" }, { key: "gyro_y", color: "#3b82f6" }, { key: "gyro_z", color: "#a3e635" }],
        minRange: 10,
    });
    plots.accel = new LivePlot($("plot-accel"), {
        series: [{ key: "accel_x", color: "#f472b6" }, { key: "accel_y", color: "#3b82f6" }, { key: "accel_z", color: "#a3e635" }],
        minRange: 4,
    });
    plots.fsr = new LivePlot($("plot-fsr"), { series: [{ key: "fsr_pct", color: "#fbbf24" }], yMin: 0, yMax: 100 });

    bindControls();
    setInterval(renderLatestTable, LATEST_TABLE_INTERVAL_MS);
    $("ctl-display-rate").addEventListener("change", (e) => socket.setRate(Number(e.target.value)));

    bus.on("samples", (samples) => {
        for (const s of samples) { for (const p of Object.values(plots)) { p.push(s); } }
        latest = samples[samples.length - 1] || latest;
    });
    bus.on("status", renderStatus);
    bus.on("heartbeat", (m) => { $("link-clients").textContent = m.clients; });
    bus.on("linkstats", renderLinkStats);
    bus.on("events", (events) => {
        for (const e of events) {
            renderEvent("event-log", e, { skipRepetitions: true });
            if (e.kind === "reset") { Object.values(plots).forEach((p) => p.clear()); }
            if (e.kind === "recording_saved") { bus.emit("recordings-changed"); }
        }
    });
    bus.on("recordings", () => {
        const select = $("ctl-recording");
        const previous = select.value;
        select.innerHTML = store.recordings.map((r) => `<option value="${escapeHtml(r.id)}">${escapeHtml(r.id)}</option>`).join("");
        if (store.recordings.some((r) => r.id === previous)) { select.value = previous; }
        updateRecordingDescription();
    });
    bus.on("ready", ({ scenarios, info, status }) => {
        const options = scenarios.map((s) => `<option value="${s.key}">${escapeHtml(s.title)}</option>`).join("");
        $("ctl-scenario").innerHTML = options;
        $("ctl-scenario").value = status.source?.scenario || info.default_scenario;
        updateScenarioDescription();
        if (status.mode === "replay") {
            selectMode("replay");
        } else if (status.mode === "hardware") {
            selectMode("hardware");
        }
        for (const line of status.log_lines) { renderEvent("event-log", { kind: "log", text: line }); }
    });
}
