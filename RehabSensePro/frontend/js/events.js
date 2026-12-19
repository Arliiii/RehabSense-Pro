/** Turns server events into readable log lines (used by several pages). */

import { addLogItem } from "./util.js";

export function eventText(e) {
    switch (e.kind) {
        case "log": return [e.text, ""];
        case "device_info": return [`device: ${e.device} (firmware ${e.firmware})`, "device_info"];
        case "gap": return [`gap: ${e.missing} packet(s) lost before #${e.sequence}`, "gap"];
        case "reset": return [`device reset detected (segment ${e.segment})`, "reset"];
        case "finished": return ["replay finished", "device_info"];
        case "recording_started": return [`recording started: ${e.id}`, "device_info"];
        case "recording_saved": return [`recording saved: ${e.id} (${e.reason})`, "device_info"];
        case "calibration_started": return [`${e.type.replace("_", " ")} calibration started`, "device_info"];
        case "calibration_done": return [`${e.type.replace("_", " ")} calibration done`, "ok"];
        case "calibration_failed": return [`calibration failed: ${e.message}`, "error"];
        case "session_completed": return [`session #${e.id} analysed and saved`, "ok"];
        case "repetition": {
            const unit = e.rep_type === "grip" ? " %" : "°";
            return [`${e.rep_type} repetition #${e.index}: peak ${e.peak_value.toFixed(1)}${unit}, `
                + `${e.duration_s.toFixed(2)} s`, "rep"];
        }
        default: return [null, ""];
    }
}

export function renderEvent(listId, e, { skipRepetitions = false } = {}) {
    if (skipRepetitions && e.kind === "repetition") { return; }
    const [text, cls] = eventText(e);
    if (text) { addLogItem(listId, text, cls, 60); }
}
