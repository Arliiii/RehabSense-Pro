"""Movement analysis (Phases 6-8): windowed metrics computed from processed samples.

repetitions   hysteresis-based repetition detection (wrist excursions, grip cycles)
smoothness    SPARC spectral arc length and velocity-peak count per movement
stability     hold detection, angle variability and residual velocity during holds
spectrum      Welch power spectral density, dominant frequency, oscillation band
correlation   normalised cross-correlation and lag between wrist and grip
rom           range-of-motion summary
engine        live analysis (runs inside the server)
offline       full-session analysis from a recording (used for reports)

Every function returns engineering quantities with units. None of them
classifies a result as normal/abnormal: there are no clinical thresholds here.
"""
