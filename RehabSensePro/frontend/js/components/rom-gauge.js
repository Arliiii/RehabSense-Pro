/**
 * RomGauge: half-circle gauge showing the current wrist angle (needle) and the
 * measured range of motion (coloured arc between max extension and max flexion).
 * Drawn on a canvas; -90 deg (extension) on the left, +90 deg (flexion) on the right.
 */

export class RomGauge {
    constructor(canvas) {
        this.canvas = canvas;
        this.ctx = canvas.getContext("2d");
        this.angle = null;
        this.maxFlexion = null;
        this.maxExtension = null;
        new ResizeObserver(() => this.draw()).observe(canvas);
    }

    update(angle, maxFlexion, maxExtension) {
        this.angle = angle;
        this.maxFlexion = maxFlexion;
        this.maxExtension = maxExtension;
        this.draw();
    }

    draw() {
        const ratio = window.devicePixelRatio || 1;
        const rect = this.canvas.getBoundingClientRect();
        if (rect.width < 10) { return; }
        this.canvas.width = Math.round(rect.width * ratio);
        this.canvas.height = Math.round(rect.height * ratio);
        const ctx = this.ctx;
        ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
        const w = rect.width;
        const h = rect.height;
        ctx.clearRect(0, 0, w, h);
        const cx = w / 2;
        const cy = h - 26;
        const r = Math.min(w / 2 - 24, h - 46);
        // angle a (deg, -90..90) -> canvas angle: -90 -> pi (left), +90 -> 0 (right)
        const toRad = (a) => Math.PI + ((Math.max(-90, Math.min(90, a)) + 90) / 180) * Math.PI;

        ctx.lineCap = "round";
        ctx.lineWidth = 14;
        ctx.strokeStyle = "#13213d";
        ctx.beginPath(); ctx.arc(cx, cy, r, Math.PI, 2 * Math.PI); ctx.stroke();

        if (this.maxFlexion !== null && this.maxExtension !== null) {
            const grad = ctx.createLinearGradient(cx - r, 0, cx + r, 0);
            grad.addColorStop(0, "#3b82f6");
            grad.addColorStop(1, "#22d3ee");
            ctx.strokeStyle = grad;
            ctx.beginPath(); ctx.arc(cx, cy, r, toRad(-this.maxExtension), toRad(this.maxFlexion)); ctx.stroke();
        }

        ctx.font = "11px Segoe UI, sans-serif";
        ctx.fillStyle = "#5b6b88";
        ctx.textAlign = "center";
        for (const a of [-90, -60, -30, 0, 30, 60, 90]) {
            const t = toRad(a);
            const x1 = cx + Math.cos(t) * (r - 12);
            const y1 = cy + Math.sin(t) * (r - 12);
            const x2 = cx + Math.cos(t) * (r - 20);
            const y2 = cy + Math.sin(t) * (r - 20);
            ctx.strokeStyle = "#2a3f66"; ctx.lineWidth = 2;
            ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
            ctx.fillText(`${a}°`, cx + Math.cos(t) * (r - 32), cy + Math.sin(t) * (r - 32) + 4);
        }
        ctx.fillText("extension", cx - r + 10, cy + 18);
        ctx.fillText("flexion", cx + r - 10, cy + 18);

        if (this.angle !== null) {
            const t = toRad(this.angle);
            ctx.strokeStyle = "#e6edf7"; ctx.lineWidth = 3;
            ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + Math.cos(t) * (r - 6), cy + Math.sin(t) * (r - 6)); ctx.stroke();
            ctx.fillStyle = "#e6edf7";
            ctx.beginPath(); ctx.arc(cx, cy, 5, 0, 2 * Math.PI); ctx.fill();
            ctx.font = "600 20px Segoe UI, sans-serif";
            ctx.fillText(`${this.angle.toFixed(1)}°`, cx, cy - r * 0.38);
        }
    }
}
