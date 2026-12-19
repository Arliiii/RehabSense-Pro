/**
 * REST API client. Every backend call goes through this module so that the
 * base URL and error handling live in one place.
 */

const API_BASE = "/api";

async function request(method, path, body) {
    const options = { method, cache: "no-store", headers: {} };
    if (body !== undefined) {
        options.headers["Content-Type"] = "application/json";
        options.body = JSON.stringify(body);
    }
    const response = await fetch(`${API_BASE}${path}`, options);
    let data = null;
    try { data = await response.json(); } catch { data = null; }
    if (!response.ok) {
        const detail = data && data.detail ? data.detail : `HTTP ${response.status}`;
        throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    return data;
}

export const api = {
    health: () => request("GET", "/health"),
    info: () => request("GET", "/info"),
    protocol: () => request("GET", "/protocol"),
    scenarios: () => request("GET", "/simulation/scenarios"),
    status: () => request("GET", "/acquisition/status"),
    start: (options) => request("POST", "/acquisition/start", options),
    stop: () => request("POST", "/acquisition/stop"),
    recordings: () => request("GET", "/recordings"),
    startRecording: (label) => request("POST", "/recordings/start", { label: label || null }),
    stopRecording: () => request("POST", "/recordings/stop"),
    generateDataset: (options) => request("POST", "/recordings/generate", options),
    deleteRecording: (id) => request("DELETE", `/recordings/${encodeURIComponent(id)}`),
    downloadUrl: (id) => `${API_BASE}/recordings/${encodeURIComponent(id)}/download`,

    // Analysis and calibration (Phases 5-8)
    analysis: () => request("GET", "/analysis"),
    resetAnalysis: () => request("POST", "/analysis/reset"),
    analysisSettings: () => request("GET", "/analysis/settings"),
    calibration: () => request("GET", "/calibration"),
    startCalibration: (kind) => request("POST", "/calibration/start", { kind }),
    resetCalibration: () => request("POST", "/calibration/reset"),

    // Sessions, subjects, reports (Phase 10)
    exercises: () => request("GET", "/sessions/exercises"),
    sessions: (subjectId) => request("GET", subjectId ? `/sessions?subject_id=${subjectId}` : "/sessions"),
    session: (id) => request("GET", `/sessions/${id}`),
    activeSession: () => request("GET", "/sessions/active"),
    startSession: (body) => request("POST", "/sessions/start", body),
    stopSession: () => request("POST", "/sessions/stop"),
    deleteSession: (id) => request("DELETE", `/sessions/${id}`),
    reanalyseSession: (id) => request("POST", `/sessions/${id}/reanalyse`),
    analyseRecording: (body) => request("POST", "/sessions/analyse", body),
    reportUrl: (id) => `${API_BASE}/sessions/${id}/report.pdf`,
    subjects: () => request("GET", "/subjects"),
    createSubject: (body) => request("POST", "/subjects", body),
    updateSubject: (id, body) => request("PATCH", `/subjects/${id}`, body),
    deleteSubject: (id) => request("DELETE", `/subjects/${id}`),
    subjectTrend: (id) => request("GET", `/subjects/${id}/trend`),

    // Hardware (Phase 11)
    ports: () => request("GET", "/hardware/ports"),
    probe: (body) => request("POST", "/hardware/probe", body),
    hardwareInfo: () => request("GET", "/hardware/info"),
    network: () => request("GET", "/hardware/network"),
    connections: () => request("GET", "/connections"),
};
