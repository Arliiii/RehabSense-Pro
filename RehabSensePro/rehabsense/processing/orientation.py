"""
Orientation foundation: tilt angles from the accelerometer.

When the hand is still, the accelerometer measures only gravity. The
direction of gravity in the sensor frame then tells us the tilt:

    roll  = atan2(a_y, a_z)
    pitch = atan2(-a_x, sqrt(a_y^2 + a_z^2))

With the mounting described in docs/ARCHITECTURE.md (sensor on the back of
the hand, forearm fixed palm down), pitch corresponds to wrist
flexion (+) / extension (-).

Limitations (important):
    - During movement the accelerometer also measures linear acceleration,
      so accelerometer-only tilt is noisy and biased during fast motion.
    - Rotation about the gravity axis (yaw) cannot be observed at all.
ComplementaryFilter (below) fuses this with the gyroscope (Phase 5).
"""

from __future__ import annotations

import math


def accel_tilt_deg(accel_x: float, accel_y: float, accel_z: float) -> tuple[float, float]:
    """Return (roll_deg, pitch_deg) computed from one accelerometer sample."""
    roll = math.degrees(math.atan2(accel_y, accel_z))
    pitch = math.degrees(math.atan2(-accel_x, math.hypot(accel_y, accel_z)))
    return roll, pitch


def vector_magnitude(x: float, y: float, z: float) -> float:
    return math.sqrt(x * x + y * y + z * z)


class ComplementaryFilter:
    """Fuses gyroscope rate and accelerometer tilt into one angle (Phase 5).

        angle_k = alpha * (angle_{k-1} + rate_k * dt) + (1 - alpha) * accel_angle_k
        alpha   = tau / (tau + dt)

    The gyroscope term is accurate over short times but its bias makes the
    integral drift. The accelerometer angle has no drift but is disturbed by
    linear acceleration during movement. The filter is a high-pass on the
    integrated gyro and a low-pass on the accelerometer angle with the same
    crossover frequency f_c = 1 / (2 * pi * tau). With tau = 0.5 s,
    f_c ~ 0.32 Hz: fast changes come from the gyro, the long-term level from gravity.
    """

    def __init__(self, time_constant_s: float = 0.5) -> None:
        if time_constant_s <= 0:
            raise ValueError("time constant must be positive")
        self.time_constant_s = time_constant_s
        self.angle: float | None = None

    def reset(self) -> None:
        self.angle = None

    def update(self, accel_angle_deg: float, rate_dps: float, dt_s: float) -> float:
        if self.angle is None or dt_s <= 0 or dt_s > 0.5:
            # First sample, or a long gap: start from the accelerometer (absolute) angle.
            self.angle = accel_angle_deg
            return self.angle
        alpha = self.time_constant_s / (self.time_constant_s + dt_s)
        predicted = self.angle + rate_dps * dt_s
        self.angle = alpha * predicted + (1.0 - alpha) * accel_angle_deg
        return self.angle
