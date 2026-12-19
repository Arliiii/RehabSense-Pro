/** Recordings page: list, generate datasets, replay, download, delete, analyse into a session. */

import { api } from "../api.js";
import { bus, store } from "../bus.js";
import { startReplay } from "./live.js";
import { loadSubjects } from "./sessions.js";
import { $, escapeHtml, formatBytes, formatDuration, showMessage } from "../util.js";

function render() {
    const tbody = $("recordings-table").querySelector("tbody");
    const recordings = store.recordings;
    if (!recordings.length) {
        tbody.innerHTML = '<tr><td colspan="7" class="muted">No recordings yet. Use "Generate dataset", "Start recording" (Live Signals) or a session.</td></tr>';
        return;
    }
    tbody.innerHTML = recordings.map((r) => {
        const tags = [
            r.is_simulated ? '<span class="tag tag-sim">simulated</span>' : '<span class="tag tag-ok">real</span>',
            r.has_truth ? '<span class="tag tag-truth">ground truth</span>' : "",
            r.complete ? "" : '<span class="tag tag-warn">incomplete</span>',
        ].join("");
        const id = escapeHtml(r.id);
        return `<tr>
            <td>${id}</td>
            <td>${escapeHtml(r.source.name || "")}${r.scenario ? " · " + escapeHtml(r.scenario) : ""}</td>
            <td>${formatDuration(r.duration_s)}</td>
            <td>${r.entries.toLocaleString("en-US")}</td>
            <td>${formatBytes(r.size_bytes)}</td>
            <td>${tags}</td>
            <td class="actions">
                <button class="btn btn-small" data-action="analyse" data-id="${id}">Analyse</button>
                <button class="btn btn-small" data-action="replay" data-id="${id}">Replay</button>
                <button class="btn btn-small" data-action="download" data-id="${id}">Download</button>
                <button class="btn btn-small btn-danger" data-action="delete" data-id="${id}">Delete</button>
            </td>
        </tr>`;
    }).join("");
}

export async function loadRecordings() {
    try {
        store.recordings = await api.recordings();
        render();
        bus.emit("recordings", store.recordings);
    } catch (error) {
        console.error(error);
    }
}

export function init() {
    $("btn-generate").addEventListener("click", async () => {
        const button = $("btn-generate");
        try {
            button.disabled = true;
            showMessage("gen-message", "Generating…");
            const info = await api.generateDataset({
                scenario: $("gen-scenario").value,
                seconds: Number.parseFloat($("gen-seconds").value),
                seed: Number.parseInt($("gen-seed").value, 10) || 0,
            });
            showMessage("gen-message", `Created ${info.id} (${info.duration_s.toFixed(0)} s, ${formatBytes(info.size_bytes)}).`);
            await loadRecordings();
        } catch (error) {
            showMessage("gen-message", error.message, true);
        } finally {
            button.disabled = false;
        }
    });
    $("recordings-table").addEventListener("click", async (event) => {
        const button = event.target.closest("button[data-action]");
        if (!button) { return; }
        const id = button.dataset.id;
        const action = button.dataset.action;
        if (action === "replay") {
            await startReplay(id);
            window.location.hash = "#live";
        } else if (action === "download") {
            window.location.href = api.downloadUrl(id);
        } else if (action === "analyse") {
            try {
                button.disabled = true;
                showMessage("rc-message", `Analysing ${id}…`);
                const subject = $("rc-subject").value.trim() || null;
                const s = await api.analyseRecording({ recording_id: id, subject_code: subject, exercise: $("rc-exercise").value });
                showMessage("rc-message", s.status === "completed"
                    ? `Session #${s.id} created${subject ? ` for ${subject}` : ""}. Open it on the Sessions page.`
                    : `Analysis failed: ${s.error}`, s.status !== "completed");
                loadSubjects();
                bus.emit("sessions-changed");
                if (s.status === "completed") { bus.emit("open-session", s.id); }
            } catch (error) {
                showMessage("rc-message", error.message, true);
            } finally {
                button.disabled = false;
            }
        } else if (action === "delete") {
            if (!window.confirm(`Delete recording ${id}? This cannot be undone. Sessions keep their analysis results.`)) { return; }
            try {
                await api.deleteRecording(id);
                showMessage("rc-message", `Deleted ${id}.`);
                await loadRecordings();
            } catch (error) {
                showMessage("rc-message", error.message, true);
            }
        }
    });
    bus.on("ready", ({ scenarios, info, exercises }) => {
        $("gen-scenario").innerHTML = scenarios.map((s) => `<option value="${s.key}">${escapeHtml(s.title)}</option>`).join("");
        $("gen-scenario").value = info.default_scenario;
        $("rc-exercise").innerHTML = exercises.map((x) => `<option>${escapeHtml(x)}</option>`).join("");
        $("rc-exercise").value = "Combined wrist + grip";
    });
    bus.on("recordings-changed", loadRecordings);
    bus.on("page", (name) => { if (name === "recordings") { loadRecordings(); } });
    loadRecordings();
}
