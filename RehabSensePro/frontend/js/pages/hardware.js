/** Hardware page: USB serial or WiFi (TCP) link, connection test (probe), connect/disconnect, status. */

import { api } from "../api.js";
import { bus } from "../bus.js";
import { selectMode } from "./live.js";
import { $, escapeHtml, formatBytes, setRows, showMessage } from "../util.js";

const VERDICT = {
    ok: ["ok", "Valid data received"],
    ok_with_errors: ["warn", "Valid data, but some lines were rejected"],
    no_data: ["error", "Port opened, but no data received"],
    invalid_data: ["error", "Data received, but no valid packet"],
    text_only: ["warn", "Only text lines received"],
    cannot_open: ["error", "Connection could not be opened"],
};

let transport = "serial";
let wifiMode = "connect";

function setTransport(value) {
    transport = value;
    for (const b of $("hw-transport").querySelectorAll("button")) {
        b.classList.toggle("active", b.dataset.transport === value);
    }
    $("hw-serial").classList.toggle("hidden", value !== "serial");
    $("hw-wifi").classList.toggle("hidden", value !== "wifi");
    if (value === "wifi") { loadNetwork(); }
}

function setWifiMode(value) {
    wifiMode = value;
    for (const b of $("hw-wifi-mode").querySelectorAll("button")) {
        b.classList.toggle("active", b.dataset.wifiMode === value);
    }
    $("hw-wifi-connect").classList.toggle("hidden", value !== "connect");
    $("hw-wifi-listen").classList.toggle("hidden", value !== "listen");
    if (value === "listen") { loadNetwork(); }
}

async function loadNetwork() {
    try {
        const n = await api.network();
        const ips = n.pc_addresses.length
            ? n.pc_addresses.map((ip) => `<code>${escapeHtml(ip)}</code>`).join(" · ")
            : '<span class="error">no network address found - is WiFi connected?</span>';
        setRows("hw-network", [
            ["This PC's address (PC_IP)", ips],
            ["Port (PC_PORT)", `${$("hw-listen-port").value || n.listen_port}`],
            ["Firewall", "inbound rule needed: run wifi_firewall.bat as administrator once"],
        ]);
    } catch (error) {
        setRows("hw-network", [["Network", `<span class="error">${escapeHtml(error.message)}</span>`]]);
    }
}

async function loadPorts() {
    const tbody = $("hw-ports").querySelector("tbody");
    tbody.innerHTML = '<tr><td colspan="4" class="muted">Searching…</td></tr>';
    try {
        const { ports } = await api.ports();
        if (!ports.length) {
            tbody.innerHTML = '<tr><td colspan="4" class="muted">No serial ports found. Plug in the ESP32 (and install the CP210x/CH340 driver), or use the fake ESP32 (socket://127.0.0.1:7777).</td></tr>';
            return;
        }
        tbody.innerHTML = ports.map((p) => `<tr>
            <td>${escapeHtml(p.device)}</td><td>${escapeHtml(p.description || "")}</td>
            <td>${p.usb_bridge ? `<span class="tag tag-ok">${escapeHtml(p.usb_bridge)}</span>` : '<span class="muted">—</span>'}</td>
            <td class="actions"><button class="btn btn-small" data-port="${escapeHtml(p.device)}">Select</button></td></tr>`).join("");
        const likely = ports.find((p) => p.likely_esp32);
        if (likely && !$("hw-port").value) { $("hw-port").value = likely.device; }
    } catch (error) {
        tbody.innerHTML = `<tr><td colspan="4" class="error">${escapeHtml(error.message)}</td></tr>`;
    }
}

function renderProbe(r) {
    const [cls, text] = VERDICT[r.verdict] || ["", r.verdict];
    const errors = Object.entries(r.parse_errors || {}).map(([k, v]) => `${k}: ${v}`).join(", ") || "none";
    $("hw-probe-result").classList.remove("hidden");
    $("hw-probe-result").innerHTML = `
        <div class="probe-verdict ${cls}">${escapeHtml(text)}</div>
        <table class="kv-table"><tbody>
            <tr><td>${r.transport === "wifi" ? "Connection" : "Port / baud"}</td><td>${escapeHtml(r.port)}${r.baud_rate ? ` · ${r.baud_rate}` : ""}${r.peer ? ` · ESP32 ${escapeHtml(r.peer)}` : ""}</td></tr>
            <tr><td>Received</td><td>${formatBytes(r.bytes)} · ${r.lines} lines in ${r.seconds} s</td></tr>
            <tr><td>Valid packets</td><td>${r.valid_packets}${r.sample_rate_hz ? ` · device rate ${r.sample_rate_hz} Hz` : ""}</td></tr>
            <tr><td>Rejected lines</td><td>${escapeHtml(errors)}</td></tr>
            <tr><td>Device (hello)</td><td>${r.device ? `${escapeHtml(r.device.device)} · firmware ${escapeHtml(r.device.firmware)}` : "no hello received (optional)"}</td></tr>
            ${r.first_error ? `<tr><td>First problem</td><td>${escapeHtml(r.first_error)}</td></tr>` : ""}
        </tbody></table>
        ${r.hints.length ? `<ul class="plain">${r.hints.map((h) => `<li>${escapeHtml(h)}</li>`).join("")}</ul>` : ""}
        ${r.log_lines.length ? `<pre>${r.log_lines.map(escapeHtml).join("\n")}</pre>` : ""}`;
}

let syncedFromStatus = false;

function renderStatus(status) {
    const src = status.source;
    if (!syncedFromStatus && src && src.name === "hardware") {
        // Opening the page while hardware mode runs: show the link that is in use.
        syncedFromStatus = true;
        if (src.transport === "wifi") {
            setTransport("wifi");
            setWifiMode(src.wifi_mode);
        }
    }
    if (!src || src.name !== "hardware") {
        setRows("hw-status", [["Hardware mode", "not active"]]);
        return;
    }
    const d = status.device;
    const wifi = src.transport === "wifi";
    setRows("hw-status", [
        [wifi ? "WiFi link" : "Port", wifi
            ? `${src.wifi_mode === "connect" ? "PC → ESP32" : "ESP32 → PC"} · ${escapeHtml(src.port)}${src.peer ? ` · ESP32 ${escapeHtml(src.peer)}` : ""}`
            : escapeHtml(src.port)],
        ["Connection", src.connected ? '<span class="ok">connected</span>'
            : `<span class="error">${wifi && src.wifi_mode === "listen" ? "waiting for the ESP32 to connect" : "disconnected — retrying every 2 s"}</span>`],
        ["Stream", `${status.link_state} · ${status.effective_rate_hz.toFixed(1)} Hz`],
        ["Received", `${formatBytes(src.bytes_received)} · ${src.lines_received.toLocaleString("en-US")} lines`],
        ["Link quality", `${status.sequence.link_quality_pct.toFixed(1)} % · lost ${status.sequence.lost} · rejected ${status.parse_errors_total}`],
        ["Connects / disconnects", `${src.connects} / ${src.disconnects}`],
        ["Dropped (PC too slow)", `${src.dropped_lines}`],
        ["Device", d ? `${escapeHtml(d.device)} · fw ${escapeHtml(d.firmware)} · ±${d.accel_range_g} g · ±${d.gyro_range_dps} °/s` : "no hello message"],
        ["Last error", src.last_error ? `<span class="error">${escapeHtml(src.last_error)}</span>` : "none"],
    ]);
}

function portSettings() {
    if (transport === "wifi") {
        return wifiMode === "connect"
            ? { transport, wifi_mode: wifiMode, host: $("hw-host").value.trim(), tcp_port: Number($("hw-tcp-port").value) || null }
            : { transport, wifi_mode: wifiMode, tcp_port: Number($("hw-listen-port").value) || null };
    }
    return {
        transport,
        port: $("hw-port").value.trim(),
        baud_rate: Number($("hw-baud").value),
        reset_on_connect: $("hw-reset").checked,
    };
}

function describeSettings(s) {
    if (s.transport !== "wifi") { return s.port; }
    return s.wifi_mode === "connect" ? `${s.host}:${s.tcp_port}` : `port ${s.tcp_port} (waiting for the ESP32)`;
}

function missing(s) {
    if (s.transport === "wifi") { return s.wifi_mode === "connect" && !s.host ? "Enter the ESP32 address first." : ""; }
    return s.port ? "" : "Enter or select a port first.";
}

export function init() {
    $("hw-transport").addEventListener("click", (e) => {
        const value = e.target.closest("button[data-transport]")?.dataset.transport;
        if (value) { setTransport(value); }
    });
    $("hw-wifi-mode").addEventListener("click", (e) => {
        const value = e.target.closest("button[data-wifi-mode]")?.dataset.wifiMode;
        if (value) { setWifiMode(value); }
    });
    $("hw-listen-port").addEventListener("change", loadNetwork);
    $("hw-refresh").addEventListener("click", loadPorts);
    $("hw-ports").addEventListener("click", (e) => {
        const port = e.target.closest("button[data-port]")?.dataset.port;
        if (port) { $("hw-port").value = port; }
    });
    $("hw-probe").addEventListener("click", async () => {
        const s = portSettings();
        if (missing(s)) { showMessage("hw-message", missing(s), true); return; }
        try {
            $("hw-probe").disabled = true;
            showMessage("hw-message", s.transport === "wifi" && s.wifi_mode === "listen"
                ? `Waiting up to 10 s for the ESP32 to connect to ${describeSettings(s)}…`
                : `Testing ${describeSettings(s)} for 3 seconds…`);
            renderProbe(await api.probe(s));
            showMessage("hw-message", "");
        } catch (error) {
            showMessage("hw-message", error.message, true);
        } finally {
            $("hw-probe").disabled = false;
        }
    });
    $("hw-connect").addEventListener("click", async () => {
        const s = portSettings();
        if (missing(s)) { showMessage("hw-message", missing(s), true); return; }
        try {
            const status = await api.start({ mode: "hardware", ...s });
            bus.emit("status", status);
            bus.emit("clear-plots");
            selectMode("hardware");
            showMessage("hw-message", `Hardware mode started (${s.transport === "wifi" ? "WiFi" : "USB"}: ${describeSettings(s)}).`);
        } catch (error) {
            showMessage("hw-message", error.message, true);
        }
    });
    bus.on("status", renderStatus);
    bus.on("ready", async () => {
        try {
            const info = await api.hardwareInfo();
            $("hw-firmware").textContent = info.firmware_sketch;
        } catch { /* optional */ }
    });
    bus.on("page", (name) => { if (name === "hardware") { loadPorts(); } });
}
