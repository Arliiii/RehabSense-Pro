# RehabSense Pro — Analysis Methods

All parameters are in `rehabsense/config.py` (`AnalysisConfig`, `CalibrationConfig`,
`SensorMountingConfig`). **None of them is a clinical threshold.** They are engineering
choices that separate movement from sensor noise, documented here so that results can
be reproduced and questioned.

The same code runs live (`LiveAnalysisEngine`, last 30 s, broadcast once per second as
`{"type": "analysis"}`) and offline on recordings (`analysis/offline.py`, used for
sessions and reports). The device timestamp is the time base everywhere.

## 1. Calibration (`processing/calibration.py`)

| Step | Duration | What is computed | Rejected when |
|---|---|---|---|
| Rest | 3 s (1–15 s) | gyro bias (mean of each axis), neutral pitch/roll, FSR rest level | gyro SD > 2 °/s on any axis or SD of \|a\| > 0.25 m/s² (hand moved) |
| Max grip | 4 s (1–15 s) | FSR 95th percentile = 100 % grip | peak − rest < 5 % ADC (sensor not squeezed) |

- Without max-grip calibration, grip is shown as **% of ADC full scale above rest**
  (`grip_scale = "pct_of_adc"`); with it, as **% of the person's own maximum**
  (`"pct_of_max_grip"`). Neither is a force in newtons.
- Calibration is cleared when the data-source type changes (simulator → hardware) and
  is stored in each recording header, so offline analysis uses the calibration that was
  active during the measurement.

## 2. Wrist angle (`processing/orientation.py`, `pipeline.py`)

- Accelerometer pitch `atan2(−a_x, √(a_y² + a_z²))` minus the neutral pitch.
- Gyro rate about the flexion axis (`flexion_gyro_axis = "y"`, `flexion_sign = +1`),
  bias-corrected.
- Complementary filter `θ = α(θ + ω·dt) + (1 − α)·θ_acc`, with `α = τ / (τ + dt)`,
  `τ = 0.5 s`. A time gap > 0.5 s or a device reset re-initialises from the accelerometer.
- Angular velocity = bias-corrected gyro rate, low-pass filtered at 15 Hz
  (4th-order Butterworth, causal, streaming biquad cascade identical to `scipy.signal.sosfilt`).

**Limitation:** one IMU on the hand measures the orientation of the hand segment, not the
joint angle. The result equals the wrist angle only if the forearm is fixed and the
sensor is mounted as described in `firmware/README.md`.

## 3. Repetitions (`analysis/repetitions.py`)

Hysteresis detector on the wrist angle (flexion = positive excursion, extension =
negative excursion) and on grip:

| Signal | Start | End | Minimum peak | Minimum duration |
|---|---|---|---|---|
| Wrist angle | \|θ\| > 10° | \|θ\| < 5° | 15° | 0.3 s |
| Grip | > 15 % | < 8 % | 20 % | 0.3 s |

Each detected excursion is extended backwards to the last slow point before the start
and forwards until the movement settles, so that the whole movement (including its slow
start and end) is used for smoothness. For each repetition: peak value, time to peak,
duration, peak velocity, number of velocity peaks and SPARC.

## 4. Smoothness (`analysis/smoothness.py`)

- **SPARC** (spectral arc length; Balasubramanian et al., *J NeuroEng Rehabil* 2015):
  arc length of the normalised Fourier magnitude spectrum of the speed profile,
  zero-padded 4 levels, cut-off 10 Hz, adaptive amplitude threshold 0.05. Closer to 0 =
  smoother. A minimum-jerk movement gives about −1.4 to −1.6.
- **Velocity peaks:** number of local speed maxima above 10 % of the movement's peak
  speed (1 = single smooth movement unit).

## 5. Stability during holds (`analysis/stability.py`)

A hold is a period ≥ 0.3 s where the 2 Hz low-pass filtered velocity is below 10 °/s.
For each hold: mean angle, angle SD, velocity RMS. The summary is weighted by hold
duration and also reported separately for holds away from neutral (|θ| ≥ 10°).

## 6. Range of motion (`analysis/rom.py`)

Maximum flexion = max(θ, 0), maximum extension = max(−θ, 0), total arc = sum, plus the
mean peak per repetition type.

## 7. Frequency spectrum (`analysis/spectrum.py`)

- Signal: wrist angular velocity resampled to a uniform 100 Hz grid.
- Welch PSD, Hann window, 512-sample segments (5.12 s, 0.195 Hz resolution), 50 %
  overlap, linear detrend. Unit (°/s)²/Hz.
- Dominant frequency over 0.3–20 Hz.
- **Oscillation band 3–12 Hz:** peak frequency (parabolic refinement on log power),
  band power and its fraction of total power, and the angle amplitude of the peak
  `A = √(2P) / (2πf)` where `P` is the power in ±2 bins around the peak.
- **Distinct peak** = peak ≥ 10 × band median **and** amplitude ≥ 0.25°. The amplitude
  limit is above the harmonics produced by fast voluntary movement in the simulator
  (≈ 0.12°, see `docs/VALIDATION.md`).

A distinct peak means "a periodic oscillation at this frequency was measured". It is not a
tremor diagnosis; the band is an analysis window, not a disease definition.

## 8. Cross-correlation (`analysis/correlation.py`)

- Wrist angle and grip resampled to 100 Hz, mean removed, normalised
  (Pearson-normalised cross-correlation) for lags −1 s … +1 s.
- Lag of the largest |r| with parabolic sub-sample refinement. **Positive lag = grip
  follows the wrist movement.**
- Not computed when either signal has SD < 1 (° or %) in the window ("signal does not
  change").

The result describes the temporal relationship of two signals in this exercise. It is
not a validated coordination score.

## 9. Validation against ground truth

The simulator writes the true wrist angle next to every raw line. Offline analysis of a
simulated recording reports angle RMSE / mean / max error and repetition counts of the
true angle. Results for all scenarios: `docs/VALIDATION.md`.
