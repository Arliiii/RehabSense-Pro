/**
 * LivePlot: lightweight real-time line plot on an HTML canvas.
 *
 * Shows the last `windowSeconds` of one or more series. Drawing runs at the
 * browser's frame rate (requestAnimationFrame), independent of how often data
 * arrives. Used for the fast-scrolling live plots (100 samples/s); Chart.js is
 * used for the analysis charts that update once per second.
 */

const MAX_POINTS = 4000;

export class LivePlot {
    /**
     * @param {HTMLCanvasElement} canvas
     * @param {{series: {key: string, label: string, color: string}[],
     *          windowSeconds?: number, yMin?: number, yMax?: number, unit?: string}} options
     */
    constructor(canvas, options) {
        this.canvas = canvas;
        this.ctx = canvas.getContext("2d");
        this.series = options.series;
        this.windowSeconds = options.windowSeconds ?? 10;
        this.fixedMin = options.yMin;
        this.fixedMax = options.yMax;
        this.unit = options.unit ?? "";
        this.minRange = options.minRange ?? 1;
        this.data = this.series.map(() => []);   // per series: [[t, value], ...]
        this.latestT = 0;
        this.dirty = true;

        new ResizeObserver(() => { this.resize(); }).observe(canvas);
        this.resize();
        // Hidden plots (other pages) have zero size and are skipped cheaply in draw().
        const loop = () => { if (this.dirty && this.canvas.offsetParent !== null) { this.draw(); } requestAnimationFrame(loop); };
        requestAnimationFrame(loop);
    }

    resize() {
        const ratio = window.devicePixelRatio || 1;
        const rect = this.canvas.getBoundingClientRect();
        this.canvas.width = Math.max(1, Math.round(rect.width * ratio));
        this.canvas.height = Math.max(1, Math.round(rect.height * ratio));
        this.ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
        this.width = rect.width;
        this.height = rect.height;
        this.dirty = true;
    }

    clear() {
        this.data = this.series.map(() => []);
        this.dirty = true;
    }

    /** Add one sample object (keys must match the series keys). */
    push(sample) {
        if (sample.t < this.latestT - 1) {
            this.clear();   // time went backwards: device reset / new stream
        }
        this.latestT = sample.t;
        this.series.forEach((s, i) => {
            const v = sample[s.key];
            if (typeof v === "number") {
                const arr = this.data[i];
                arr.push([sample.t, v]);
                if (arr.length > MAX_POINTS) { arr.splice(0, arr.length - MAX_POINTS); }
            }
        });
        this.dirty = true;
    }

    _range(tStart) {
        if (this.fixedMin !== undefined && this.fixedMax !== undefined) {
            return [this.fixedMin, this.fixedMax];
        }
        let min = Infinity;
        let max = -Infinity;
        for (const arr of this.data) {
            for (const [t, v] of arr) {
                if (t >= tStart) { min = Math.min(min, v); max = Math.max(max, v); }
            }
        }
        if (!Number.isFinite(min)) { return [-1, 1]; }
        if (this.fixedMin !== undefined) { min = Math.min(min, this.fixedMin); }
        if (this.fixedMax !== undefined) { max = Math.max(max, this.fixedMax); }
        const span = Math.max(max - min, this.minRange);
        const mid = (max + min) / 2;
        min = mid - span / 2;
        max = mid + span / 2;
        const pad = Math.max(span * 0.1, 0.5);
        return [min - pad, max + pad];
    }

    draw() {
        this.dirty = false;
        const { ctx, width, height } = this;
        const left = 46;
        const right = 10;
        const top = 10;
        const bottom = 22;
        const plotW = width - left - right;
        const plotH = height - top - bottom;
        ctx.clearRect(0, 0, width, height);
        if (plotW <= 0 || plotH <= 0) { return; }

        const tEnd = Math.max(this.latestT, this.windowSeconds);
        const tStart = tEnd - this.windowSeconds;
        const [yMin, yMax] = this._range(tStart);
        const x = (t) => left + ((t - tStart) / this.windowSeconds) * plotW;
        const y = (v) => top + (1 - (v - yMin) / (yMax - yMin)) * plotH;

        // Grid and axis labels
        ctx.font = "11px Segoe UI, sans-serif";
        ctx.fillStyle = "#5b6b88";
        ctx.strokeStyle = "rgba(42, 63, 102, 0.55)";
        ctx.lineWidth = 1;
        for (let i = 0; i <= 4; i++) {
            const v = yMin + ((yMax - yMin) * i) / 4;
            const yy = Math.round(y(v)) + 0.5;
            ctx.beginPath(); ctx.moveTo(left, yy); ctx.lineTo(width - right, yy); ctx.stroke();
            ctx.textAlign = "right";
            const shown = Math.abs(v) < 1e-9 ? 0 : v;
            ctx.fillText(shown.toFixed(Math.abs(yMax - yMin) < 10 ? 1 : 0).replace(/^-0(\.0)?$/, "0"), left - 6, yy + 4);
        }
        ctx.textAlign = "center";
        for (let s = Math.ceil(tStart); s <= tEnd; s += 2) {
            const xx = Math.round(x(s)) + 0.5;
            ctx.beginPath(); ctx.moveTo(xx, top); ctx.lineTo(xx, top + plotH); ctx.stroke();
            ctx.fillText(`${s}s`, xx, height - 6);
        }

        // Series
        ctx.save();
        ctx.beginPath(); ctx.rect(left, top, plotW, plotH); ctx.clip();
        ctx.lineWidth = 1.8;
        this.series.forEach((s, i) => {
            const arr = this.data[i];
            ctx.strokeStyle = s.color;
            ctx.beginPath();
            let started = false;
            for (const [t, v] of arr) {
                if (t < tStart - 0.1) { continue; }
                if (!started) { ctx.moveTo(x(t), y(v)); started = true; } else { ctx.lineTo(x(t), y(v)); }
            }
            ctx.stroke();
        });
        ctx.restore();
    }
}
