"""
PDF session report (Phase 10), generated with fpdf2 (pure Python).

Contents
    page 1  session details, data-source label (SIMULATED DATA when applicable),
            calibration, key metrics, wrist angle and grip over time
    page 2  repetitions table, spectrum (PSD), cross-correlation, hold stability
    page 3  trend over the subject's sessions (if there are at least 2),
            simulator validation (simulated data only), method notes and limitations

Plots are drawn directly with PDF vector commands (lines, polylines), so no
plotting library is needed and the plots stay sharp when printed.
The DejaVu Sans font is embedded so Turkish characters and symbols such as
the degree sign are printed correctly.

Every page states that RehabSense Pro is an engineering assessment tool and
not a medical device. The report contains measured values only; it does not
classify results as normal or abnormal.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Sequence

from fpdf import FPDF
from fpdf.enums import XPos, YPos

from rehabsense.config import APP_NAME, APP_VERSION, FONTS_DIR

NAVY = (11, 22, 44)
CYAN = (8, 145, 178)
BLUE = (37, 99, 235)
AMBER = (217, 119, 6)
PURPLE = (124, 58, 237)
GREY = (100, 116, 139)
LIGHT = (226, 232, 240)
TEXT = (15, 23, 42)
DISCLAIMER = ("Engineering assessment tool - not a clinically validated medical or diagnostic device. "
              "Values are measurements, not diagnoses.")


def _fmt(value: Any, unit: str = "", digits: int = 1) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int,)) and not isinstance(value, bool):
        return f"{value}{(' ' + unit) if unit else ''}"
    try:
        return f"{float(value):.{digits}f}{(' ' + unit) if unit else ''}"
    except (TypeError, ValueError):
        return str(value)


def _duration(seconds: float | None) -> str:
    if seconds is None:
        return "-"
    m, s = divmod(int(round(seconds)), 60)
    return f"{m} min {s:02d} s"


class ReportPDF(FPDF):
    def __init__(self, simulated: bool) -> None:
        super().__init__(orientation="P", unit="mm", format="A4")
        self.simulated = simulated
        self.add_font("DejaVu", "", str(FONTS_DIR / "DejaVuSans.ttf"))
        self.add_font("DejaVu", "B", str(FONTS_DIR / "DejaVuSans-Bold.ttf"))
        self.set_auto_page_break(auto=True, margin=18)
        self.set_margins(15, 15, 15)
        self.set_title("RehabSense Pro session report")
        self.set_author(APP_NAME)
        self.set_creator(f"{APP_NAME} {APP_VERSION}")

    def header(self) -> None:
        self.set_fill_color(*NAVY)
        self.rect(0, 0, 210, 14, style="F")
        self.set_xy(15, 4)
        self.set_font("DejaVu", "B", 11)
        self.set_text_color(255, 255, 255)
        self.cell(60, 6, "RehabSense Pro")
        self.set_font("DejaVu", "", 8)
        self.set_text_color(165, 243, 252)
        self.cell(0, 6, "Hand & Wrist Rehabilitation · Session report", align="R")
        if self.simulated:
            self.set_xy(15, 15.5)
            self.set_fill_color(*PURPLE)
            self.set_text_color(255, 255, 255)
            self.set_font("DejaVu", "B", 8)
            self.cell(180, 5, "SIMULATED DATA - synthetic signals from the software simulator, not a real measurement",
                      align="C", fill=True)
        self.set_text_color(*TEXT)
        self.set_y(24 if self.simulated else 20)

    def footer(self) -> None:
        self.set_y(-13)
        self.set_draw_color(*LIGHT)
        self.line(15, self.get_y(), 195, self.get_y())
        self.set_font("DejaVu", "", 6.5)
        self.set_text_color(*GREY)
        self.cell(150, 5, DISCLAIMER)
        self.cell(0, 5, f"Page {self.page_no()}/{{nb}}", align="R")

    # ------------------------------------------------------------ building blocks
    def section(self, title: str) -> None:
        if self.get_y() > 255:
            self.add_page()
        self.ln(2)
        self.set_font("DejaVu", "B", 11)
        self.set_text_color(*CYAN)
        self.cell(0, 7, title, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_draw_color(*CYAN)
        self.line(15, self.get_y(), 195, self.get_y())
        self.ln(2)
        self.set_text_color(*TEXT)

    def kv_table(self, rows: Sequence[tuple[str, str]], col: float = 45, width: float = 180,
                 columns: int = 2) -> None:
        self.set_font("DejaVu", "", 8.5)
        cell_w = width / columns
        for i in range(0, len(rows), columns):
            for key, value in rows[i:i + columns]:
                self.set_text_color(*GREY)
                self.cell(col, 5.5, key)
                self.set_text_color(*TEXT)
                self.cell(cell_w - col, 5.5, value)
            self.ln(5.5)

    def metric_cards(self, cards: Sequence[tuple[str, str, str]]) -> None:
        """Grid of (label, value, hint) cards, 4 per row."""
        w, h, gap = 43, 19, 2.6
        x0, top = 15, self.get_y()
        for i, (label, value, hint) in enumerate(cards):
            y = top + (i // 4) * (h + gap)
            x = x0 + (i % 4) * (w + gap)
            self.set_fill_color(241, 245, 249)
            self.set_draw_color(*LIGHT)
            self.rect(x, y, w, h, style="DF")
            self.set_xy(x + 2.5, y + 1.8)
            self.set_font("DejaVu", "", 6.8)
            self.set_text_color(*GREY)
            self.cell(w - 5, 3.5, label.upper())
            self.set_xy(x + 2.5, y + 6)
            self.set_font("DejaVu", "B", 12)
            self.set_text_color(*TEXT)
            self.cell(w - 5, 6, value)
            self.set_xy(x + 2.5, y + 13)
            self.set_font("DejaVu", "", 6.3)
            self.set_text_color(*GREY)
            self.cell(w - 5, 3.5, hint)
        rows = (len(cards) + 3) // 4
        self.set_y(top + rows * (h + gap) + 1)
        self.set_text_color(*TEXT)

    def table(self, headers: Sequence[str], rows: Sequence[Sequence[str]], widths: Sequence[float]) -> None:
        self.set_font("DejaVu", "B", 7.5)
        self.set_fill_color(*NAVY)
        self.set_text_color(255, 255, 255)
        for h, w in zip(headers, widths):
            self.cell(w, 6, h, border=0, align="C", fill=True)
        self.ln(6)
        self.set_font("DejaVu", "", 7.5)
        self.set_text_color(*TEXT)
        for i, row in enumerate(rows):
            if self.get_y() > 270:
                self.add_page()
            fill = i % 2 == 0
            self.set_fill_color(241, 245, 249)
            for value, w in zip(row, widths):
                self.cell(w, 5, value, border=0, align="C", fill=fill)
            self.ln(5)

    def note(self, text: str, size: float = 8) -> None:
        self.set_font("DejaVu", "", size)
        self.set_text_color(*GREY)
        self.multi_cell(0, 4.2, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_text_color(*TEXT)

    def plot(self, x: float, y: float, w: float, h: float, series: list[dict], *,
             title: str, x_label: str, y_label: str, x_range: tuple[float, float] | None = None,
             y_range: tuple[float, float] | None = None, shade: tuple[float, float] | None = None,
             zero_line: bool = False, vline: float | None = None) -> None:
        """Line plot. series = [{"x": [...], "y": [...], "color": (r,g,b), "label": str}]"""
        xs = [v for s in series for v in s["x"]]
        ys = [v for s in series for v in s["y"] if v is not None]
        if not xs or not ys:
            return
        x_min, x_max = x_range or (min(xs), max(xs))
        y_min, y_max = y_range or (min(ys), max(ys))
        if y_max - y_min < 1e-9:
            y_min, y_max = y_min - 1, y_max + 1
        if not y_range:
            pad = (y_max - y_min) * 0.08
            y_min, y_max = y_min - pad, y_max + pad
        if x_max - x_min < 1e-9:
            x_max = x_min + 1
        left, bottom = x + 12, y + h - 8
        pw, ph = w - 14, h - 15

        def px(v: float) -> float:
            return left + (v - x_min) / (x_max - x_min) * pw

        def py(v: float) -> float:
            return bottom - (min(max(v, y_min), y_max) - y_min) / (y_max - y_min) * ph

        self.set_font("DejaVu", "B", 8)
        self.set_text_color(*TEXT)
        self.set_xy(x, y)
        self.cell(w, 4, title)
        # legend
        lx = x + w
        self.set_font("DejaVu", "", 6.5)
        for s in reversed(series):
            label = s.get("label")
            if not label:
                continue
            tw = self.get_string_width(label) + 7
            lx -= tw
            self.set_draw_color(*s["color"])
            self.set_line_width(0.8)
            self.line(lx, y + 2, lx + 4, y + 2)
            self.set_xy(lx + 4.5, y)
            self.set_text_color(*GREY)
            self.cell(tw - 4.5, 4, label)
        if shade:
            self.set_fill_color(254, 243, 199)
            sx0, sx1 = px(max(shade[0], x_min)), px(min(shade[1], x_max))
            self.rect(sx0, bottom - ph, sx1 - sx0, ph, style="F")
        # grid + ticks
        self.set_line_width(0.1)
        self.set_draw_color(*LIGHT)
        self.set_font("DejaVu", "", 6)
        self.set_text_color(*GREY)
        for i in range(5):
            gy = y_min + (y_max - y_min) * i / 4
            self.line(left, py(gy), left + pw, py(gy))
            self.set_xy(x, py(gy) - 1.5)
            self.cell(11, 3, f"{gy:.3g}", align="R")
        for i in range(6):
            gx = x_min + (x_max - x_min) * i / 5
            self.line(px(gx), bottom, px(gx), bottom - ph)
            self.set_xy(px(gx) - 8, bottom + 0.5)
            self.cell(16, 3, f"{gx:.3g}", align="C")
        self.set_draw_color(*GREY)
        self.rect(left, bottom - ph, pw, ph)
        if zero_line and y_min < 0 < y_max:
            self.set_draw_color(*GREY)
            self.line(left, py(0), left + pw, py(0))
        if vline is not None and x_min <= vline <= x_max:
            self.set_draw_color(220, 38, 38)
            self.set_line_width(0.3)
            self.line(px(vline), bottom, px(vline), bottom - ph)
        self.set_xy(left, bottom + 3.5)
        self.cell(pw, 3, x_label, align="C")
        with self.rotation(90, x + 1.5, y + h / 2):
            self.set_xy(x + 1.5 - ph / 2, y + h / 2 - 1.5)
            self.cell(ph, 3, y_label, align="C")
        # data
        self.set_line_width(0.35)
        for s in series:
            pts = [(px(a), py(b)) for a, b in zip(s["x"], s["y"]) if b is not None and x_min <= a <= x_max]
            if len(pts) > 1:
                self.set_draw_color(*s["color"])
                self.polyline(pts)
        self.set_line_width(0.2)
        self.set_text_color(*TEXT)


def build_session_report(session: dict[str, Any], trend: list[dict] | None = None) -> bytes:
    """Create the PDF for one completed session. Returns the PDF file content."""
    metrics = session.get("metrics") or {}
    simulated = bool(session.get("is_simulated"))
    pdf = ReportPDF(simulated)
    pdf.alias_nb_pages()
    pdf.add_page()

    # ---------------------------------------------------------------- title
    pdf.set_font("DejaVu", "B", 17)
    pdf.cell(0, 9, f"Session #{session['id']} - {session.get('exercise') or 'Exercise'}",
             new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("DejaVu", "", 8.5)
    pdf.set_text_color(*GREY)
    pdf.cell(0, 5, f"Generated {datetime.now().strftime('%Y-%m-%d %H:%M')} by {APP_NAME} {APP_VERSION}",
             new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_text_color(*TEXT)

    subject = session.get("subject_code") or "-"
    if session.get("subject_name"):
        subject += f" ({session['subject_name']})"
    link = metrics.get("link") or {}
    cal = metrics.get("calibration") or {}
    source = session.get("source") or "-"
    if session.get("scenario"):
        source += f" · scenario {session['scenario']}"
    pdf.section("Session")
    pdf.kv_table([
        ("Subject", subject),
        ("Date / time", (session.get("started_at") or "-").replace("T", " ")),
        ("Duration", _duration(metrics.get("duration_s"))),
        ("Samples analysed", _fmt(metrics.get("samples"))),
    ], col=32)
    pdf.kv_table([
        ("Data source", source + (" (SIMULATED)" if simulated else "")),
        ("Link quality", f"{_fmt(link.get('link_quality_pct'), '%', 2)} · lost {link.get('lost', 0)} · "
                         f"corrupt {link.get('parse_errors', 0)} · resets {link.get('resets', 0)}"),
        ("Rest calibration", "yes" if cal.get("rest_calibrated") else "no (angles relative to sensor zero)"),
        ("Grip scale", "% of calibrated max grip" if cal.get("grip_scale") == "pct_of_max_grip"
         else "% of ADC full scale above rest"),
    ], col=32, columns=1)
    if session.get("notes"):
        pdf.note(f"Notes: {session['notes']}")

    # ---------------------------------------------------------------- metrics
    rom = metrics.get("rom") or {}
    reps = metrics.get("repetitions") or {}
    smooth = metrics.get("smoothness") or {}
    stab = metrics.get("stability") or {}
    grip = metrics.get("grip") or {}
    band = ((metrics.get("spectrum") or {}).get("band")) or {}
    corr = metrics.get("correlation") or {}
    pdf.section("Key measurements")
    pdf.metric_cards([
        ("Max flexion", _fmt(rom.get("max_flexion_deg"), "°"), "largest + wrist angle"),
        ("Max extension", _fmt(rom.get("max_extension_deg"), "°"), "largest - wrist angle"),
        ("Total arc", _fmt(rom.get("total_arc_deg"), "°"), "flexion + extension"),
        ("Repetitions", f"{reps.get('flexion', 0)} / {reps.get('extension', 0)} / {reps.get('grip', 0)}",
         "flexion / extension / grip"),
        ("Smoothness (SPARC)", _fmt(smooth.get("sparc_mean"), "", 2), "closer to 0 = smoother"),
        ("Hold steadiness", _fmt(stab.get("angle_sd_deg"), "°", 2), "angle SD during holds"),
        ("Grip peak", _fmt(grip.get("peak_pct"), "%"),
         "of max grip" if grip.get("scale") == "pct_of_max_grip" else "of ADC full scale"),
        ("Oscillation peak", _fmt(band.get("peak_hz"), "Hz", 2) if band.get("distinct_peak") else "none",
         f"amplitude {_fmt(band.get('angle_amplitude_deg'), '°', 2)}" if band.get("distinct_peak")
         else f"no distinct peak {band.get('low_hz', 3):g}-{band.get('high_hz', 12):g} Hz"),
    ])
    if corr.get("available"):
        pdf.note(f"Wrist-grip cross-correlation: peak r = {_fmt(corr.get('r_peak'), '', 2)} at lag "
                 f"{_fmt(corr.get('lag_s'), 's', 3)} (positive lag = grip follows the wrist).")
    else:
        pdf.note("Wrist-grip cross-correlation: not available (one of the signals did not vary enough).")

    # ---------------------------------------------------------------- time series
    series = metrics.get("series") or {}
    if series.get("t"):
        pdf.section("Signals over time")
        y = pdf.get_y()
        pdf.plot(15, y, 180, 50, [{"x": series["t"], "y": series["wrist_angle_deg"], "color": CYAN,
                                   "label": "wrist angle"}],
                 title="Wrist angle (+ flexion / - extension)", x_label="time (s)", y_label="angle (°)",
                 zero_line=True)
        pdf.plot(15, y + 52, 180, 42, [{"x": series["t"], "y": series["grip_pct"], "color": AMBER,
                                        "label": "grip"}],
                 title="Relative grip", x_label="time (s)", y_label="grip (%)")
        pdf.set_y(y + 96)

    # ---------------------------------------------------------------- page 2
    pdf.add_page()
    items = reps.get("items") or []
    pdf.section(f"Repetitions ({len(items)})")
    if items:
        rows = []
        for r in items[:40]:
            unit = "%" if r["kind"] == "grip" else "°"
            rows.append([str(len(rows) + 1), r["kind"], f"{r['start_s']:.1f}", f"{r['duration_s']:.2f}",
                         f"{r['peak_value']:.1f} {unit}", f"{r['peak_velocity']:.0f}",
                         _fmt(r.get("sparc"), "", 2), _fmt(r.get("velocity_peaks")),
                         _fmt(r.get("hold_s"), "", 2)])
        pdf.table(["#", "type", "start (s)", "duration (s)", "peak", "peak rate", "SPARC", "vel. peaks",
                   "hold (s)"], rows, [10, 22, 18, 22, 24, 20, 18, 22, 22])
        if len(items) > 40:
            pdf.note(f"... {len(items) - 40} more repetitions not listed.")
        pdf.note("Peak rate: deg/s for wrist, %/s for grip. Hold: time within 90 % of the peak.")
    else:
        pdf.note("No repetitions were detected with the configured detection thresholds.")

    spectrum = metrics.get("spectrum")
    if spectrum and spectrum.get("freqs"):
        pdf.section("Frequency analysis (Welch PSD of wrist angular velocity)")
        y = pdf.get_y()
        pdf.plot(15, y, 88, 55, [{"x": spectrum["freqs"], "y": spectrum["psd"], "color": BLUE, "label": "PSD"}],
                 title="Power spectral density", x_label="frequency (Hz)", y_label="(°/s)²/Hz",
                 x_range=(0, spectrum["freqs"][-1]), y_range=(0, max(spectrum["psd"]) * 1.08 or 1),
                 shade=(band.get("low_hz", 3), band.get("high_hz", 12)))
        if corr.get("available") and corr.get("lags"):
            pdf.plot(107, y, 88, 55, [{"x": corr["lags"], "y": corr["r"], "color": PURPLE, "label": "r(lag)"}],
                     title="Wrist-grip cross-correlation", x_label="lag (s)", y_label="r",
                     y_range=(-1, 1), zero_line=True, vline=corr.get("lag_s"))
        pdf.set_y(y + 57)
        pdf.kv_table([
            ("Dominant frequency", _fmt(spectrum.get("dominant_hz"), "Hz", 2)),
            ("Resolution", _fmt(spectrum.get("resolution_hz"), "Hz", 3)),
            ("Band searched", f"{band.get('low_hz', 3):g}-{band.get('high_hz', 12):g} Hz (shaded)"),
            ("Band peak", _fmt(band.get("peak_hz"), "Hz", 2)),
            ("Band power fraction", _fmt((band.get("power_fraction") or 0) * 100, "%", 1)),
            ("Oscillation amplitude", _fmt(band.get("angle_amplitude_deg"), "°", 2)),
        ])

    pdf.section("Hold stability")
    pdf.kv_table([
        ("Holds detected", _fmt(stab.get("holds"))),
        ("Total hold time", _fmt(stab.get("hold_time_s"), "s")),
        ("Angle SD (all holds)", _fmt(stab.get("angle_sd_deg"), "°", 3)),
        ("Velocity RMS (all holds)", _fmt(stab.get("velocity_rms_dps"), "°/s", 2)),
        ("Angle SD (away from neutral)", _fmt((stab.get("away_from_neutral") or {}).get("angle_sd_deg"), "°", 3)),
        ("Velocity RMS (away from neutral)",
         _fmt((stab.get("away_from_neutral") or {}).get("velocity_rms_dps"), "°/s", 2)),
    ], col=52)

    # ---------------------------------------------------------------- trend, validation, methods
    if trend and len(trend) >= 2:
        if pdf.get_y() > 150:
            pdf.add_page()
        pdf.section(f"Trend for subject {session.get('subject_code')} ({len(trend)} sessions)")
        idx = list(range(1, len(trend) + 1))
        y = pdf.get_y()
        pdf.plot(15, y, 88, 52, [
            {"x": idx, "y": [t.get("max_flexion_deg") for t in trend], "color": CYAN, "label": "flexion"},
            {"x": idx, "y": [t.get("max_extension_deg") for t in trend], "color": BLUE, "label": "extension"},
        ], title="Max ROM per session", x_label="session number", y_label="angle (°)")
        pdf.plot(107, y, 88, 52, [
            {"x": idx, "y": [t.get("sparc_mean") for t in trend], "color": PURPLE, "label": "SPARC"},
        ], title="Smoothness per session", x_label="session number", y_label="SPARC")
        pdf.set_y(y + 54)
        rows = [[str(i), (t["started_at"] or "")[:16].replace("T", " "), _fmt(t.get("max_flexion_deg"), "°"),
                 _fmt(t.get("max_extension_deg"), "°"), _fmt(t.get("flexion_reps")), _fmt(t.get("sparc_mean"), "", 2),
                 _fmt(t.get("grip_peak_pct"), "%"), "sim" if t.get("is_simulated") else "real"]
                for i, t in zip(idx, trend)][-20:]
        pdf.table(["#", "date", "flexion", "extension", "flex reps", "SPARC", "grip peak", "data"], rows,
                  [10, 34, 22, 24, 20, 20, 24, 18])
        pdf.note("Compare sessions only if the sensor mounting, calibration and exercise were the same.")

    validation = metrics.get("validation")
    if validation:
        pdf.section("Simulator validation (ground truth available)")
        pdf.kv_table([
            ("Angle RMSE", _fmt(validation.get("angle_rmse_deg"), "°", 2)),
            ("Max abs. angle error", _fmt(validation.get("angle_max_abs_error_deg"), "°", 2)),
            ("True max flexion", _fmt(validation.get("true_max_flexion_deg"), "°")),
            ("True max extension", _fmt(validation.get("true_max_extension_deg"), "°")),
            ("True flexion reps", _fmt(validation.get("true_flexion_reps"))),
            ("True extension reps", _fmt(validation.get("true_extension_reps"))),
        ], col=45)
        pdf.note("The simulator knows the true wrist angle. These numbers show how accurately the "
                 "processing chain recovers it from noisy simulated sensor data. Most of the remaining "
                 "error during fast movement is the ~15 ms delay of the real-time low-pass filter.")

    pdf.section("Methods")
    pdf.note(
        "Wrist angle: 4th-order Butterworth low-pass (15 Hz), complementary filter (tau 0.5 s) fusing the "
        "gyroscope rate with the accelerometer tilt, relative to the calibrated neutral position. "
        "Repetitions: hysteresis detector (start 10°, end 5°, minimum peak 15°); grip: 15 % / 8 %, minimum "
        "peak 20 %. Smoothness: SPARC spectral arc length (Balasubramanian et al. 2015) per movement unit. "
        "Holds: 2 Hz low-pass velocity below 10 °/s for at least 0.3 s. Spectrum: Welch, Hann window, "
        "512-sample segments, linear detrend. Cross-correlation: normalised, ±1 s, parabolic peak refinement. "
        "All thresholds are signal-processing parameters, not clinical criteria.")
    pdf.section("Measurement limitations")
    pdf.note(
        "- One MPU6050 on the hand measures the orientation of the hand relative to gravity, not the wrist "
        "joint angle; ROM is valid only with the documented sensor mounting and a fixed, horizontal forearm.\n"
        "- Rotation about the vertical axis (yaw) is not measured (no magnetometer).\n"
        "- FSR406 values are relative pressure, not force in newtons, unless calibrated with known weights.\n"
        "- Frequency analysis reports oscillation components; it is not a tremor diagnosis.\n"
        "- Cross-correlation describes a time relationship between signals; it is not a validated "
        "coordination score.\n"
        "- This report must not be used for diagnosis or treatment decisions.")
    return bytes(pdf.output())
