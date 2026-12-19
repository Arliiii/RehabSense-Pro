# RehabSense Pro — Validation Report (software, simulated data)

This report checks that the **software** recovers known values from the simulator.
It does **not** show clinical accuracy: the simulator is a model, and real sensors
(mounting, soft tissue, yaw drift without a magnetometer, FSR non-linearity) must be validated
separately, for example against a goniometer and known weights.

Reproduce on any PC:

```
.venv\Scripts\activate
python tools\validate_algorithms.py
```

## 1. Ground-truth comparison (60 s per scenario, seed 42, v1.0.0; unchanged in v1.1.0)

```
scenario                    RMSE max err    flex     ext grip      max flex  SPARC  osc Hz osc deg peak  lag s  link % time s
-----------------------------------------------------------------------------------------------------------------------------
combined_exercise           0.80    1.48   9/9     8/8      9    44.8/45.0   -1.43    3.71    0.01   no  0.151   100.0   0.31
device_reset                0.79    1.48   8/9     8/8      8    45.0/45.0   -1.43    3.71    0.01   no  0.150   100.0   0.32
faulty_link                 0.83    1.62   9/9     8/8      9    44.8/45.0   -1.43    3.70    0.01   no  0.151    97.0   0.31
flexion_extension_fast      1.35    2.72  16/16   16/16     0    44.6/45.0   -1.40    3.44    0.12   no      -   100.0   0.32
flexion_extension_slow      0.57    1.08   6/6     6/6      0    44.9/45.0   -1.46    3.12    0.00   no      -   100.0   0.30
grip_release                0.10    0.17   0/0     0/0     17     0.0/0.0        -    5.84    0.00   no      -   100.0   0.28
rest_calibration            0.10    0.17   0/0     0/0      0     0.0/0.0        -    5.84    0.00   no      -   100.0   0.38
tremor_like_oscillation     1.56    4.22   9/9     9/9      9    47.6/46.5   -3.22    6.00    1.50  yes  0.142   100.0   0.38
unstable_timing             0.80    2.63   9/9     8/8      9    45.2/45.0   -1.43    3.67    0.01   no  0.153   100.0   0.36

```

Columns: wrist-angle RMSE and maximum absolute error (°) against the true angle;
measured/true flexion and extension repetitions; grip repetitions; measured/true maximum
flexion (°); mean SPARC; peak frequency and amplitude in the 3–12 Hz band and whether it
counts as a distinct peak; wrist→grip lag (s); link quality (%); offline analysis time.

## 2. Findings

| Item | Result | Comment |
|---|---|---|
| Wrist angle | RMSE 0.6–1.4° for normal movement, 1.6° with a 6 Hz oscillation | Mainly the ≈ 15 ms delay of the causal 15 Hz low-pass filter during fast movement |
| Repetitions | Equal to the truth in all scenarios except `device_reset` (8/9 flexion) | The repetition in progress at the moment of a device reboot is discarded on purpose |
| Max flexion | Within 0.5° of truth; 47.6 vs 46.5° with oscillation | The oscillation adds to the peak; the "true" value is the movement plus oscillation |
| Oscillation | 6.00 Hz, 1.50° detected (true 6 Hz, 1.5°) | No distinct peak in any scenario without oscillation |
| Fast movement | Band peak 0.12° at 3.4 Hz, **not** flagged | Harmonics of fast voluntary movement; the 0.25° amplitude limit is set above this |
| SPARC | −1.40 … −1.46 for minimum-jerk movement, −3.22 with oscillation | Literature value for minimum-jerk ≈ −1.4 to −1.6 |
| Cross-correlation | 0.150–0.153 s (true grip lag 0.150 s); 0.142 s with oscillation | r ≈ 0.89 |
| Link faults | 97 % link quality reported for `faulty_link`; analysis unaffected | Lost/corrupted/duplicated lines are rejected by the parser |
| Speed | 0.3–0.45 s to analyse 60 s of data | Measured in the Linux build environment; a Windows laptop may differ |

## 3. Automated tests

`run_tests.bat` runs 188 tests, including:

- `tests/test_analysis.py` — calibration, complementary filter, repetitions, ROM, SPARC,
  hold stability, spectrum (6 Hz synthetic oscillation, noise without peak),
  cross-correlation (known 0.2 s lag), offline ground-truth comparison, live engine.
- `tests/test_serial.py` — hardware mode without hardware: line splitting, `loop://`
  serial port, reconnect after open failure, port probe verdicts, and an end-to-end run
  with `tools/fake_esp32.py` over `socket://`.
- `tests/test_wifi.py` — WiFi (TCP) mode in both directions with `tools/fake_esp32.py`,
  reconnect after a closed, refused or silent connection, WiFi connection test.
- `tests/test_sessions_api.py` — subjects, sessions start/stop, PDF report, trend,
  re-analysis, recording analysis, calibration endpoints, SQLite database.

## 4. What has not been validated

- Real Windows execution (developed and tested on Linux, Python 3.12 and 3.13).
- A real ESP32, MPU6050, FSR406, Windows COM port or WiFi network.
- The firmware has not been compiled with the ESP32 toolchain or run on a board.
- Accuracy on a human wrist (requires a goniometer comparison).
- Grip force in newtons (the FSR is reported as relative pressure).
