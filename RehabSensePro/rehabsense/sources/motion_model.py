"""
Synthetic wrist and grip motion model used by the simulator.

Physical assumptions (see docs/ARCHITECTURE.md, "Measurement limitations"):
    - The MPU6050 is mounted on the back of the hand (dorsum).
    - The forearm rests fixed and horizontal, palm down.
    - Sensor axes: +x towards the fingertips, +y towards the thumb side,
      +z out of the back of the hand (pointing up at rest).
    - Wrist flexion/extension is a rotation about the sensor y axis.
      Positive angle = flexion (fingers move down), negative = extension.

From the true wrist angle theta(t) the model derives what an ideal MPU6050
would measure, then adds bias and noise:

    Accelerometer (specific force, sensor frame):
        a_x = -g*sin(theta) - r*omega^2       (gravity + centripetal)
        a_y =  0
        a_z =  g*cos(theta) - r*alpha         (gravity + tangential)
    Gyroscope:
        gyro_y = d(theta)/dt

where r is the distance from the wrist joint to the sensor, omega the angular
velocity (rad/s) and alpha the angular acceleration (rad/s^2).

Movements use the minimum-jerk profile, a standard smooth model of human
point-to-point movement:  s(tau) = 10 tau^3 - 15 tau^4 + 6 tau^5,  tau in [0, 1].

All numbers here are simulation parameters. They are not clinical values.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

STANDARD_GRAVITY = 9.80665


# --------------------------------------------------------------------------
# Minimum-jerk primitive
# --------------------------------------------------------------------------
def minimum_jerk(tau: float) -> tuple[float, float, float]:
    """Return (s, ds/dtau, d2s/dtau2) of the minimum-jerk profile for tau in [0, 1]."""
    tau = min(max(tau, 0.0), 1.0)
    s = 10 * tau**3 - 15 * tau**4 + 6 * tau**5
    ds = 30 * tau**2 - 60 * tau**3 + 30 * tau**4
    dds = 60 * tau - 180 * tau**2 + 120 * tau**3
    return s, ds, dds


@dataclass(frozen=True)
class Segment:
    """One piece of a periodic trajectory: move from start to end in `duration` seconds."""

    start: float
    end: float
    duration: float


class PeriodicTrajectory:
    """A repeating sequence of minimum-jerk segments (holds are segments with start == end)."""

    def __init__(self, segments: list[Segment]) -> None:
        if not segments:
            raise ValueError("trajectory needs at least one segment")
        self.segments = segments
        self.period = sum(seg.duration for seg in segments)
        if self.period <= 0:
            raise ValueError("trajectory period must be positive")

    def evaluate(self, t: float) -> tuple[float, float, float]:
        """Return (value, first derivative, second derivative) at time t (seconds)."""
        local = t % self.period
        for seg in self.segments:
            if local < seg.duration or seg is self.segments[-1]:
                tau = local / seg.duration if seg.duration > 0 else 1.0
                s, ds, dds = minimum_jerk(tau)
                delta = seg.end - seg.start
                value = seg.start + delta * s
                velocity = delta * ds / seg.duration
                acceleration = delta * dds / seg.duration**2
                return value, velocity, acceleration
            local -= seg.duration
        raise RuntimeError("unreachable")  # pragma: no cover


# --------------------------------------------------------------------------
# Motion parameters
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class MotionParameters:
    """Parameters of one simulated exercise. All values are simulation settings."""

    # Wrist flexion/extension
    wrist_enabled: bool = True
    flexion_deg: float = 45.0
    extension_deg: float = 35.0
    move_time_s: float = 1.2          # time for one movement (e.g. neutral -> flexion)
    hold_time_s: float = 0.5          # hold at the end positions
    rest_time_s: float = 1.0          # rest at neutral between cycles
    speed: float = 1.0                # >1 = faster movements (divides the times)

    # Grip
    grip_enabled: bool = True
    grip_intensity: float = 0.7       # 0..1, fraction of max_grip_force_n
    grip_squeeze_s: float = 0.6
    grip_hold_s: float = 1.0
    grip_release_s: float = 0.6
    grip_rest_s: float = 1.2
    grip_follows_wrist: bool = False  # True: grip is synchronised with wrist flexion
    grip_lag_s: float = 0.15          # grip delay relative to wrist (ground truth for correlation)

    # Tremor-like oscillation (added to the wrist angle)
    tremor_enabled: bool = False
    tremor_frequency_hz: float = 6.0
    tremor_amplitude_deg: float = 1.5

    # Sensor geometry and characteristics
    sensor_radius_m: float = 0.08     # wrist joint -> sensor distance
    noise_scale: float = 1.0          # multiplies all sensor noise levels (0 = noise-free)
    accel_noise_ms2: float = 0.03
    gyro_noise_dps: float = 0.05
    gyro_bias_max_dps: float = 1.5    # per-run constant bias drawn from +-this value
    max_grip_force_n: float = 10.0
    fsr_half_scale_force_n: float = 3.0   # force giving half of full-scale ADC
    fsr_rest_adc: int = 30
    fsr_noise_adc: float = 8.0


@dataclass(frozen=True)
class TruthState:
    """Ground-truth values at one instant (used to validate algorithms later)."""

    wrist_angle_deg: float
    wrist_velocity_dps: float
    wrist_acceleration_dps2: float
    grip_force_n: float


class MotionModel:
    """Computes ground-truth wrist angle and grip force as a function of time."""

    def __init__(self, params: MotionParameters) -> None:
        self.params = params
        speed = max(params.speed, 0.05)
        move = params.move_time_s / speed
        hold = params.hold_time_s / speed
        rest = params.rest_time_s / speed

        flex, ext = params.flexion_deg, -abs(params.extension_deg)
        self.wrist = PeriodicTrajectory([
            Segment(0.0, flex, move),
            Segment(flex, flex, hold),
            Segment(flex, 0.0, move),
            Segment(0.0, ext, move),
            Segment(ext, ext, hold),
            Segment(ext, 0.0, move),
            Segment(0.0, 0.0, rest),
        ])

        force = params.grip_intensity * params.max_grip_force_n
        if params.grip_follows_wrist:
            # Squeeze while the wrist flexes, release while it returns: same period as wrist.
            self.grip = PeriodicTrajectory([
                Segment(0.0, force, move),
                Segment(force, force, hold),
                Segment(force, 0.0, move),
                Segment(0.0, 0.0, self.wrist.period - (2 * move + hold)),
            ])
        else:
            self.grip = PeriodicTrajectory([
                Segment(0.0, force, params.grip_squeeze_s / speed),
                Segment(force, force, params.grip_hold_s / speed),
                Segment(force, 0.0, params.grip_release_s / speed),
                Segment(0.0, 0.0, params.grip_rest_s / speed),
            ])

    def truth(self, t: float) -> TruthState:
        p = self.params
        angle = velocity = accel = 0.0
        if p.wrist_enabled:
            angle, velocity, accel = self.wrist.evaluate(t)

        if p.tremor_enabled and p.tremor_amplitude_deg > 0:
            w = 2 * math.pi * p.tremor_frequency_hz
            a = p.tremor_amplitude_deg
            angle += a * math.sin(w * t)
            velocity += a * w * math.cos(w * t)
            accel += -a * w * w * math.sin(w * t)

        force = 0.0
        if p.grip_enabled:
            force, _, _ = self.grip.evaluate(max(t - p.grip_lag_s, 0.0)
                                             if p.grip_follows_wrist else t)
            force = max(force, 0.0)

        return TruthState(angle, velocity, accel, force)

    # ----------------------------------------------------------- sensor model
    def ideal_imu(self, state: TruthState) -> tuple[tuple[float, float, float],
                                                    tuple[float, float, float]]:
        """Noise-free accelerometer (m/s^2) and gyroscope (deg/s) readings."""
        theta = math.radians(state.wrist_angle_deg)
        omega = math.radians(state.wrist_velocity_dps)
        alpha = math.radians(state.wrist_acceleration_dps2)
        r = self.params.sensor_radius_m
        g = STANDARD_GRAVITY

        accel = (-g * math.sin(theta) - r * omega**2,
                 0.0,
                 g * math.cos(theta) - r * alpha)
        gyro = (0.0, state.wrist_velocity_dps, 0.0)
        return accel, gyro

    def ideal_fsr_adc(self, force_n: float) -> float:
        """FSR in a voltage divider: saturating response, ADC = 4095 * F / (F + F_half)."""
        p = self.params
        span = 4095 - p.fsr_rest_adc
        return p.fsr_rest_adc + span * force_n / (force_n + p.fsr_half_scale_force_n)
