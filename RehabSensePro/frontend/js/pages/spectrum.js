/** Frequency Spectrum page: Welch PSD of the wrist angular velocity (Phase 7). */

import { bus, store } from "../bus.js";
import { COLORS, lineChart, setSeries } from "../components/charts.js";
import { $, fmt } from "../util.js";

let chart = null;

function render(a) {
    const sp = a.spectrum;
    if (!sp) {
        $("sp-meta").textContent = "Waiting for at least 2.6 s of continuous data…";
        return;
    }
    const band = sp.band;
    $("sp-dominant").textContent = fmt(sp.dominant_hz, 2, " Hz");
    $("sp-peak").textContent = fmt(band.peak_hz, 2, " Hz");
    $("sp-band").textContent = `${band.low_hz}–${band.high_hz} Hz band`;
    $("sp-amp").textContent = fmt(band.angle_amplitude_deg, 2, "°");
    $("sp-frac").textContent = band.power_fraction === null ? "—" : `${(band.power_fraction * 100).toFixed(1)} %`;
    $("sp-distinct").textContent = band.distinct_peak ? "distinct oscillation peak found" : "no distinct peak in the band";
    $("sp-distinct").className = `stat-hint ${band.distinct_peak ? "warn-text" : ""}`;
    $("sp-meta").textContent = `Welch method · Hann window · ${sp.duration_s} s analysed · resolution ${sp.resolution_hz} Hz · unit ${sp.unit}`;
    if (!chart || $("sp-chart").offsetParent === null) { return; }
    setSeries(chart, 0, sp.freqs, sp.psd.map((v) => ($("sp-log").checked ? Math.max(v, 1e-6) : v)));
    chart.options.plugins.band = { from: band.low_hz, to: band.high_hz };
    chart.options.plugins.marker = band.distinct_peak ? { x: band.peak_hz, label: `${band.peak_hz.toFixed(2)} Hz`, color: COLORS.amber } : {};
    chart.options.scales.y.type = $("sp-log").checked ? "logarithmic" : "linear";
    chart.update();
}

export function init() {
    chart = lineChart($("sp-chart"), {
        datasets: [{ label: "PSD", color: COLORS.blue, fill: true }],
        xTitle: "frequency (Hz)", yTitle: "(°/s)²/Hz", xMin: 0, xMax: 20, legend: false,
    });
    bus.on("analysis", render);
    $("sp-log").addEventListener("change", () => render(store.analysis || {}));
    bus.on("page", (name) => { if (name === "spectrum") { render(store.analysis || {}); } });
}
