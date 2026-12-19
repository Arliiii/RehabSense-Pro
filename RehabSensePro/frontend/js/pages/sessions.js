/** Sessions & Reports page: start/stop measurement sessions, session list, details, PDF report. */

import { api } from "../api.js";
import { bus, store } from "../bus.js";
import { COLORS, lineChart, setSeries } from "../components/charts.js";
import { $, escapeHtml, fmt, formatDate, formatDuration, showMessage } from "../util.js";

let chart = null;
let selectedId = null;
let lastActive = false;

const STATUS_TAG = {
    completed: "tag-ok", recording: "tag-rec", analysing: "tag-warn", failed: "tag-error",
};

export async function loadSubjects() {
    try {
        store.subjects = await api.subjects();
        $("se-subject-list").innerHTML = store.subjects
            .map((s) => `<option value="${escapeHtml(s.code)}">${escapeHtml(s.display_name || "")}</option>`).join("");
        bus.emit("subjects", store.subjects);
    } catch (error) { console.error(error); }
}

async function loadSessions() {
    try {
        const sessions = await api.sessions();
        const tbody = $("se-table").querySelector("tbody");
        if (!sessions.length) {
            tbody.innerHTML = '<tr><td colspan="10" class="muted">No sessions yet. Start one above, or analyse a recording on the Recordings page.</td></tr>';
            return;
        }
        tbody.innerHTML = sessions.map((s) => {
            const sum = s.summary || {};
            return `<tr class="${s.id === selectedId ? "selected" : ""}" data-id="${s.id}">
                <td>${s.id}</td><td>${formatDate(s.started_at)}</td>
                <td>${escapeHtml(s.subject_code || "—")}</td><td>${escapeHtml(s.exercise)}</td>
                <td>${formatDuration(s.duration_s)}</td>
                <td>${s.is_simulated ? '<span class="tag tag-sim">simulated</span>' : '<span class="tag tag-ok">real</span>'}</td>
                <td><span class="tag ${STATUS_TAG[s.status] || ""}">${s.status}</span></td>
                <td>${fmt(sum.total_arc_deg, 1, "°")}</td>
                <td>${sum.flexion_reps ?? "—"} / ${sum.extension_reps ?? "—"} / ${sum.grip_reps ?? "—"}</td>
                <td class="actions">
                    <button class="btn btn-small" data-action="view" data-id="${s.id}">View</button>
                    ${s.status === "completed" ? `<a class="btn btn-small" href="${api.reportUrl(s.id)}" target="_blank" rel="noopener">PDF</a>` : ""}
                </td></tr>`;
        }).join("");
    } catch (error) {
        showMessage("se-message", error.message, true);
    }
}

function metricCard(label, value, hint = "") {
    return `<div class="mini-card"><span>${escapeHtml(label)}</span><b>${value}</b><small>${escapeHtml(hint)}</small></div>`;
}

async function showSession(id) {
    selectedId = id;
    document.querySelectorAll("#se-table tbody tr").forEach((tr) => tr.classList.toggle("selected", Number(tr.dataset.id) === id));
    let s;
    try { s = await api.session(id); } catch (error) { showMessage("se-message", error.message, true); return; }
    $("sd-title").textContent = `Session #${s.id} · ${s.subject_code || "no subject"}`;
    $("sd-actions").innerHTML = `
        ${s.status === "completed" ? `<a class="btn btn-small btn-primary" href="${api.reportUrl(s.id)}" target="_blank" rel="noopener">Open PDF report</a>` : ""}
        ${s.recording_id ? '<button class="btn btn-small" data-sd="reanalyse">Re-analyse</button>' : ""}
        <button class="btn btn-small btn-danger" data-sd="delete">Delete</button>`;
    const m = s.metrics;
    if (!m) {
        $("sd-body").innerHTML = `<p>Status: <b>${s.status}</b>${s.error ? ` — ${escapeHtml(s.error)}` : ""}</p>`;
        $("sd-chart-box").classList.add("hidden");
        return;
    }
    const sum = s.summary || {};
    const band = m.spectrum?.band || {};
    const val = m.validation;
    $("sd-body").innerHTML = `
        <p class="muted small">${formatDate(s.started_at)} · ${escapeHtml(s.exercise)} · ${formatDuration(m.duration_s)} ·
            ${s.is_simulated ? '<span class="tag tag-sim">SIMULATED DATA</span>' : '<span class="tag tag-ok">real sensor data</span>'}
            · link quality ${fmt(m.link?.link_quality_pct, 1, " %")}${s.notes ? ` · ${escapeHtml(s.notes)}` : ""}</p>
        <div class="mini-grid">
            ${metricCard("Max flexion", fmt(sum.max_flexion_deg, 1, "°"))}
            ${metricCard("Max extension", fmt(sum.max_extension_deg, 1, "°"))}
            ${metricCard("Total arc", fmt(sum.total_arc_deg, 1, "°"))}
            ${metricCard("Reps F / E / G", `${sum.flexion_reps} / ${sum.extension_reps} / ${sum.grip_reps}`)}
            ${metricCard("SPARC", fmt(sum.sparc_mean, 2), "closer to 0 = smoother")}
            ${metricCard("Hold SD", fmt(sum.hold_angle_sd_deg, 2, "°"))}
            ${metricCard("Grip peak", fmt(sum.grip_peak_pct, 1, " %"), sum.grip_scale === "pct_of_max_grip" ? "of max grip" : "of ADC")}
            ${metricCard("Oscillation", band.distinct_peak ? `${fmt(band.peak_hz, 2, " Hz")}` : "none", band.distinct_peak ? `${fmt(band.angle_amplitude_deg, 2, "°")}` : "no distinct peak")}
        </div>
        ${val ? `<p class="muted small">Simulator validation: angle RMSE ${fmt(val.angle_rmse_deg, 2, "°")}, true reps ${val.true_flexion_reps}/${val.true_extension_reps}.</p>` : ""}`;
    $("sd-chart-box").classList.remove("hidden");
    if (chart && m.series) {
        setSeries(chart, 0, m.series.t, m.series.wrist_angle_deg);
        setSeries(chart, 1, m.series.t, m.series.grip_pct);
        chart.update();
    }
}

function renderActive(s) {
    $("se-rec").classList.toggle("hidden", !s.active);
    $("se-start").disabled = s.active;
    $("se-stop").disabled = !s.active;
    if (s.active) {
        const a = store.analysis;
        const reps = a ? `${a.repetitions.flexion} / ${a.repetitions.extension} / ${a.repetitions.grip}` : "—";
        $("se-status").textContent = `Session #${s.session_id} · subject ${s.subject_code} · ${s.exercise}\n`
            + `${formatDuration(s.elapsed_s)} recorded · repetitions F/E/G ${reps}`;
    } else if (lastActive) {
        $("se-status").textContent = "Session finished. Analysis results are in the table.";
        loadSessions();
    }
    lastActive = s.active;
}

export function init() {
    chart = lineChart($("sd-chart"), {
        datasets: [{ label: "wrist angle (°)", color: COLORS.cyan }, { label: "grip (%)", color: COLORS.amber, yAxisID: "y2" }],
        xTitle: "time (s)", yTitle: "angle (°)", y2: "grip (%)", y2Min: 0,
    });
    $("se-start").addEventListener("click", async () => {
        const code = $("se-subject").value.trim();
        if (!code) { showMessage("se-message", "Enter a subject code (e.g. S001).", true); return; }
        try {
            $("se-start").disabled = true;
            await api.startSession({ subject_code: code, exercise: $("se-exercise").value, notes: $("se-notes").value.trim() });
            showMessage("se-message", "Session started — recording and counting.");
            loadSubjects();
        } catch (error) {
            showMessage("se-message", error.message, true);
            $("se-start").disabled = false;
        }
    });
    $("se-stop").addEventListener("click", async () => {
        try {
            $("se-stop").disabled = true;
            showMessage("se-message", "Stopping and analysing the recording…");
            const s = await api.stopSession();
            showMessage("se-message", s.status === "completed" ? `Session #${s.id} saved.` : `Session #${s.id}: ${s.status} ${s.error || ""}`, s.status !== "completed");
            await loadSessions();
            await showSession(s.id);
            bus.emit("sessions-changed");
        } catch (error) {
            showMessage("se-message", error.message, true);
        }
    });
    $("se-refresh").addEventListener("click", loadSessions);
    $("se-table").addEventListener("click", (e) => {
        const button = e.target.closest("button[data-action='view']");
        const row = e.target.closest("tr[data-id]");
        if (button) { showSession(Number(button.dataset.id)); } else if (row && !e.target.closest("a")) { showSession(Number(row.dataset.id)); }
    });
    $("sd-actions").addEventListener("click", async (e) => {
        const action = e.target.closest("button[data-sd]")?.dataset.sd;
        if (!action || selectedId === null) { return; }
        try {
            if (action === "delete") {
                if (!window.confirm(`Delete session #${selectedId} from the database? The raw recording file is kept.`)) { return; }
                await api.deleteSession(selectedId);
                selectedId = null;
                $("sd-body").innerHTML = "Session deleted.";
                $("sd-actions").innerHTML = "";
                $("sd-chart-box").classList.add("hidden");
            } else if (action === "reanalyse") {
                showMessage("se-message", "Re-analysing…");
                await api.reanalyseSession(selectedId);
                showMessage("se-message", "Re-analysed with the current algorithms.");
                await showSession(selectedId);
            }
            await loadSessions();
            bus.emit("sessions-changed");
        } catch (error) {
            showMessage("se-message", error.message, true);
        }
    });
    bus.on("session", renderActive);
    bus.on("ready", ({ exercises }) => {
        const options = exercises.map((x) => `<option>${escapeHtml(x)}</option>`).join("");
        $("se-exercise").innerHTML = options;
        $("se-exercise").value = "Combined wrist + grip";
    });
    bus.on("events", (events) => { if (events.some((e) => e.kind === "session_completed")) { loadSessions(); } });
    bus.on("sessions-changed", () => { if (store.page !== "sessions") { loadSessions(); } });
    bus.on("page", (name) => { if (name === "sessions") { loadSessions(); } });
    bus.on("open-session", (id) => { window.location.hash = "#sessions"; showSession(id); });
    loadSubjects();
    loadSessions();
}
