/**
 * Chart.js helpers with the dashboard's dark theme. Chart.js is loaded as a
 * classic script (vendor/chart.umd.min.js) and available as window.Chart.
 */

const Chart = window.Chart;

export const COLORS = {
    cyan: "#22d3ee", blue: "#3b82f6", amber: "#fbbf24", green: "#34d399",
    purple: "#a78bfa", pink: "#f472b6", grey: "#64748b", red: "#f87171",
};

if (Chart) {
    Chart.defaults.color = "#8a9bb8";
    Chart.defaults.borderColor = "rgba(42, 63, 102, 0.55)";
    Chart.defaults.font.family = "Segoe UI, system-ui, sans-serif";
    Chart.defaults.font.size = 11;
    Chart.defaults.animation = false;
    Chart.defaults.maintainAspectRatio = false;
    Chart.defaults.plugins.legend.labels.boxWidth = 14;
    Chart.defaults.plugins.legend.labels.boxHeight = 3;
}

/** Shaded vertical band (e.g. the oscillation band in the spectrum). */
const bandPlugin = {
    id: "band",
    beforeDatasetsDraw(chart, _args, options) {
        if (!options || options.from === undefined) { return; }
        const { ctx, chartArea, scales } = chart;
        const x0 = scales.x.getPixelForValue(options.from);
        const x1 = scales.x.getPixelForValue(options.to);
        ctx.save();
        ctx.fillStyle = options.color || "rgba(251, 191, 36, 0.10)";
        ctx.fillRect(Math.max(x0, chartArea.left), chartArea.top,
            Math.min(x1, chartArea.right) - Math.max(x0, chartArea.left), chartArea.bottom - chartArea.top);
        ctx.restore();
    },
};

/** Vertical marker line at options.x (e.g. the correlation lag). */
const markerPlugin = {
    id: "marker",
    afterDatasetsDraw(chart, _args, options) {
        if (!options || options.x === undefined || options.x === null) { return; }
        const { ctx, chartArea, scales } = chart;
        const x = scales.x.getPixelForValue(options.x);
        if (x < chartArea.left || x > chartArea.right) { return; }
        ctx.save();
        ctx.strokeStyle = options.color || COLORS.red;
        ctx.setLineDash([4, 4]);
        ctx.beginPath(); ctx.moveTo(x, chartArea.top); ctx.lineTo(x, chartArea.bottom); ctx.stroke();
        if (options.label) {
            ctx.fillStyle = options.color || COLORS.red;
            ctx.fillText(options.label, Math.min(x + 6, chartArea.right - 60), chartArea.top + 12);
        }
        ctx.restore();
    },
};

/**
 * XY line chart.
 * @param {HTMLCanvasElement} canvas
 * @param {{datasets: {label: string, color: string, fill?: boolean, yAxisID?: string}[],
 *          xTitle?: string, yTitle?: string, yMin?: number, yMax?: number, xMin?: number,
 *          xMax?: number, legend?: boolean, points?: boolean, xTicks?: object}} options
 */
export function lineChart(canvas, options) {
    if (!Chart) { return null; }
    return new Chart(canvas, {
        type: "line",
        data: {
            datasets: options.datasets.map((d) => ({
                label: d.label,
                data: [],
                borderColor: d.color,
                backgroundColor: d.fill ? `${d.color}22` : d.color,
                fill: Boolean(d.fill),
                borderWidth: d.width ?? 1.8,
                pointRadius: options.points ? 3 : 0,
                pointHoverRadius: options.points ? 5 : 3,
                tension: options.points ? 0.2 : 0,
                spanGaps: true,
                yAxisID: d.yAxisID || "y",
            })),
        },
        options: {
            parsing: false,
            normalized: true,
            interaction: { mode: "nearest", intersect: false, axis: "x" },
            plugins: {
                legend: { display: options.legend ?? options.datasets.length > 1 },
                band: options.band || {},
                marker: options.marker || {},
                tooltip: { callbacks: options.tooltip || {} },
            },
            scales: {
                x: {
                    type: options.xType || "linear",
                    min: options.xMin, max: options.xMax,
                    title: { display: Boolean(options.xTitle), text: options.xTitle },
                    ticks: options.xTicks || {},
                },
                y: {
                    type: options.yType || "linear",
                    min: options.yMin, max: options.yMax,
                    title: { display: Boolean(options.yTitle), text: options.yTitle },
                },
                ...(options.y2 ? { y2: { position: "right", grid: { drawOnChartArea: false },
                    title: { display: true, text: options.y2 }, min: options.y2Min, max: options.y2Max } } : {}),
            },
        },
        plugins: [bandPlugin, markerPlugin],
    });
}

/** Replace the data of dataset i with xs/ys arrays and redraw. */
export function setSeries(chart, index, xs, ys) {
    if (!chart) { return; }
    const data = [];
    for (let i = 0; i < xs.length; i++) {
        data.push({ x: xs[i], y: ys[i] ?? null });
    }
    chart.data.datasets[index].data = data;
}
