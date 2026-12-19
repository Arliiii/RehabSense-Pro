/** 3D Hand page: large Three.js hand model driven by live data (Phase 9). */

import { bus } from "../bus.js";
import { HandView } from "../components/hand3d.js";
import { $, escapeHtml } from "../util.js";

let view = null;

export function init() {
    try {
        view = new HandView($("hand-large"), { showAxes: true, interactive: true });
    } catch (error) {
        $("hand-large").innerHTML = `<p class="muted">3D view not available in this browser (WebGL): ${escapeHtml(error.message)}</p>`;
        return;
    }
    $("h3-reset-view").addEventListener("click", () => view.resetCamera());
    $("h3-axes").addEventListener("change", (e) => view.setAxesVisible(e.target.checked));
    bus.on("samples", (samples) => {
        const s = samples[samples.length - 1];
        if (!s) { return; }
        view.setPose(s.wrist_angle_deg, s.roll_fused_deg, s.grip_pct);
        if ($("h3-angle").offsetParent !== null) {
            $("h3-angle").textContent = `${s.wrist_angle_deg >= 0 ? "+" : ""}${s.wrist_angle_deg.toFixed(1)}° ${s.wrist_angle_deg >= 0 ? "flexion" : "extension"}`;
            $("h3-roll").textContent = `${s.roll_fused_deg.toFixed(1)}°`;
            $("h3-grip").textContent = `${s.grip_pct.toFixed(1)} %`;
        }
    });
}
