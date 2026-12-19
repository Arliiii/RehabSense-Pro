/** History & Trends page: subjects, per-subject trend charts across sessions. */

import { api } from "../api.js";
import { bus, store } from "../bus.js";
import { COLORS, lineChart, setSeries } from "../components/charts.js";
import { loadSubjects } from "./sessions.js";
import { $, escapeHtml, fmt, formatDate, setRows, showMessage } from "../util.js";

const charts = {};
let currentSubject = null;

function renderSubjectSelect() {
    const select = $("hi-subject");
    const previous = select.value;
    select.innerHTML = store.subjects.length
        ? store.subjects.map((s) => `<option value="${s.id}">${escapeHtml(s.code)}${s.display_name ? " · " + escapeHtml(s.display_name) : ""} (${s.session_count})</option>`).join("")
        : '<option value="">no subjects yet</option>';
    if (store.subjects.some((s) => String(s.id) === previous)) { select.value = previous; }
}

async function loadTrend() {
    const id = Number($("hi-subject").value);
    if (!id) {
        setRows("hi-subject-table", [["Subject", "none — create one or start a session"]]);
        return;
    }
    let data;
    try { data = await api.subjectTrend(id); } catch (error) { showMessage("hi-message", error.message, true); return; }
    currentSubject = data.subject;
    setRows("hi-subject-table", [
        ["Code", escapeHtml(data.subject.code)],
        ["Created", formatDate(data.subject.created_at)],
        ["Sessions", `${data.subject.session_count} (completed: ${data.sessions.length})`],
        ["Last session", formatDate(data.subject.last_session)],
    ]);
    $("hi-name").value = data.subject.display_name || "";
    $("hi-notes").value = data.subject.notes || "";

    const s = data.sessions;
    const x = s.map((_, i) => i + 1);
    const label = (i) => `#${s[i - 1]?.id} ${formatDate(s[i - 1]?.started_at)}`;
    for (const chart of Object.values(charts)) {
        chart.options.scales.x.ticks = { stepSize: 1, precision: 0 };
        chart.options.plugins.tooltip.callbacks = { title: (items) => label(items[0].parsed.x) };
    }
    setSeries(charts.rom, 0, x, s.map((v) => v.max_flexion_deg));
    setSeries(charts.rom, 1, x, s.map((v) => v.max_extension_deg));
    setSeries(charts.rom, 2, x, s.map((v) => v.total_arc_deg));
    setSeries(charts.reps, 0, x, s.map((v) => v.flexion_reps));
    setSeries(charts.reps, 1, x, s.map((v) => v.extension_reps));
    setSeries(charts.reps, 2, x, s.map((v) => v.grip_reps));
    setSeries(charts.sparc, 0, x, s.map((v) => v.sparc_mean));
    setSeries(charts.grip, 0, x, s.map((v) => v.grip_peak_pct));
    Object.values(charts).forEach((c) => c.update());
    const mixed = new Set(s.map((v) => v.is_simulated)).size > 1;
    $("hi-note").textContent = `${s.length} completed session(s). x axis = session number (oldest first).`
        + (mixed ? " Warning: simulated and real sessions are mixed." : "")
        + " Compare sessions only with the same sensor mounting, calibration and exercise.";

    $("hi-table").querySelector("tbody").innerHTML = s.length ? s.slice().reverse().map((v) => `<tr>
        <td>${v.id}</td><td>${formatDate(v.started_at)}</td><td>${escapeHtml(v.exercise)}</td>
        <td>${fmt(v.max_flexion_deg, 1, "°")}</td><td>${fmt(v.max_extension_deg, 1, "°")}</td>
        <td>${v.flexion_reps ?? "—"} / ${v.extension_reps ?? "—"} / ${v.grip_reps ?? "—"}</td>
        <td>${fmt(v.sparc_mean, 2)}</td><td>${fmt(v.hold_angle_sd_deg, 2, "°")}</td><td>${fmt(v.grip_peak_pct, 1, " %")}</td>
        <td>${v.is_simulated ? '<span class="tag tag-sim">sim</span>' : '<span class="tag tag-ok">real</span>'}</td>
        <td class="actions"><button class="btn btn-small" data-open="${v.id}">Open</button>
            <a class="btn btn-small" href="${api.reportUrl(v.id)}" target="_blank" rel="noopener">PDF</a></td></tr>`).join("")
        : '<tr><td colspan="11" class="muted">No completed sessions for this subject.</td></tr>';
}

export function init() {
    charts.rom = lineChart($("hi-rom"), {
        datasets: [{ label: "flexion", color: COLORS.cyan }, { label: "extension", color: COLORS.blue },
            { label: "total arc", color: COLORS.green }], points: true, yMin: 0,
    });
    charts.reps = lineChart($("hi-reps"), {
        datasets: [{ label: "flexion", color: COLORS.cyan }, { label: "extension", color: COLORS.blue },
            { label: "grip", color: COLORS.amber }], points: true, yMin: 0,
    });
    charts.sparc = lineChart($("hi-sparc"), { datasets: [{ label: "SPARC", color: COLORS.purple }], points: true, legend: false });
    charts.grip = lineChart($("hi-grip"), { datasets: [{ label: "grip peak", color: COLORS.amber }], points: true, legend: false, yMin: 0 });

    $("hi-subject").addEventListener("change", loadTrend);
    $("hi-table").addEventListener("click", (e) => {
        const id = e.target.closest("button[data-open]")?.dataset.open;
        if (id) { bus.emit("open-session", Number(id)); }
    });
    $("hi-save").addEventListener("click", async () => {
        if (!currentSubject) { return; }
        try {
            await api.updateSubject(currentSubject.id, { display_name: $("hi-name").value, notes: $("hi-notes").value });
            showMessage("hi-message", "Saved.");
            await loadSubjects();
        } catch (error) { showMessage("hi-message", error.message, true); }
    });
    $("hi-delete").addEventListener("click", async () => {
        if (!currentSubject) { return; }
        if (!window.confirm(`Delete subject ${currentSubject.code}? Its sessions are kept without a subject.`)) { return; }
        try {
            await api.deleteSubject(currentSubject.id);
            currentSubject = null;
            showMessage("hi-message", "Subject deleted.");
            await loadSubjects();
        } catch (error) { showMessage("hi-message", error.message, true); }
    });
    $("hi-create").addEventListener("click", async () => {
        try {
            const s = await api.createSubject({ code: $("hi-new-code").value.trim(), display_name: $("hi-new-name").value.trim() });
            showMessage("hi-create-message", `Subject ${s.code} created.`);
            $("hi-new-code").value = "";
            $("hi-new-name").value = "";
            await loadSubjects();
            $("hi-subject").value = String(s.id);
            loadTrend();
        } catch (error) { showMessage("hi-create-message", error.message, true); }
    });
    bus.on("subjects", () => { renderSubjectSelect(); if (store.page === "history") { loadTrend(); } });
    bus.on("page", (name) => { if (name === "history") { loadSubjects(); } });
}
