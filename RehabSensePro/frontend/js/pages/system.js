/** System page: runtime, architecture, WebSocket connections, analysis parameters, protocol schema. */

import { api } from "../api.js";
import { bus } from "../bus.js";
import { $, escapeHtml, fmt, setRows } from "../util.js";

function formatRange(field) {
    const f = (n) => (Number.isInteger(n) ? n.toString() : n.toFixed(1));
    return `${f(field.minimum)} … ${f(field.maximum)}`;
}

async function loadConnections() {
    try {
        const data = await api.connections();
        $("sy-connections").querySelector("tbody").innerHTML = data.connections.map((c) => `<tr>
            <td>#${c.client_id}</td><td>${c.rate_hz} Hz</td><td>${c.messages_sent}</td><td>${c.messages_dropped}</td>
            <td>${fmt(c.last_rtt_ms, 1, " ms")}</td></tr>`).join("") || '<tr><td colspan="5" class="muted">none</td></tr>';
    } catch (error) { console.error(error); }
}

export function init() {
    $("sy-conn-refresh").addEventListener("click", loadConnections);
    bus.on("ready", async ({ info }) => {
        const runtime = { ...info.runtime, version: info.version, "sample rate": `${info.sample_rate_hz} Hz`, "serial baud": info.serial_baud_rate };
        setRows("runtime-table", Object.entries(runtime).map(([k, v]) => [k, escapeHtml(v)]));
        $("protocol-version").textContent = info.protocol_version;
        $("protocol-baud").textContent = info.serial_baud_rate;
        try {
            const protocol = await api.protocol();
            $("protocol-table").querySelector("tbody").innerHTML = protocol.fields
                .map((f) => `<tr><td>${f.name}</td><td>${f.kind}</td><td>${f.unit}</td>
                     <td>${formatRange(f)}</td><td>${escapeHtml(f.description)}</td></tr>`).join("");
            const s = await api.analysisSettings();
            const a = s.analysis;
            setRows("sy-settings", [
                ["Complementary filter τ", `${a.complementary_time_constant_s} s`],
                ["Repetition start / end / min peak", `${a.rep_start_deg}° / ${a.rep_end_deg}° / ${a.rep_min_peak_deg}°`],
                ["Grip start / end / min peak", `${a.grip_start_pct} % / ${a.grip_end_pct} % / ${a.grip_min_peak_pct} %`],
                ["Hold velocity threshold", `${a.hold_velocity_dps} °/s for ≥ ${a.hold_min_duration_s} s`],
                ["Live analysis window", `${a.window_s} s (updated every ${a.update_interval_s} s)`],
                ["Welch segment", `${a.spectrum_segment} samples`],
                ["Oscillation band", `${a.oscillation_band_hz[0]}–${a.oscillation_band_hz[1]} Hz`],
                ["Cross-correlation lags", `±${a.max_lag_s} s`],
                ["Sensor mounting", `flexion axis ${s.mounting.flexion_gyro_axis}, sign ${s.mounting.flexion_sign}`],
            ]);
        } catch (error) { console.error(error); }
    });
    bus.on("page", (name) => { if (name === "system") { loadConnections(); } });
}
