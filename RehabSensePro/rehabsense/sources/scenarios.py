"""
Predefined, repeatable simulation scenarios.

A scenario = motion parameters + fault-injection settings + a default seed.
With the same scenario and seed the simulator produces exactly the same data,
which makes tests and demonstrations repeatable.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields, replace
from typing import Any

from rehabsense.sources.motion_model import MotionParameters


@dataclass(frozen=True)
class FaultInjection:
    """Link and device faults applied by the simulator."""

    drop_probability: float = 0.0       # sample lost (sequence still increments)
    corrupt_probability: float = 0.0    # JSON line truncated / damaged
    duplicate_probability: float = 0.0  # same line sent twice
    timing_jitter_ms: float = 0.0       # std. deviation of device timestamp jitter
    reset_interval_s: float = 0.0       # simulated device reboot every N seconds (0 = never)

    @property
    def enabled(self) -> bool:
        return (self.drop_probability > 0 or self.corrupt_probability > 0
                or self.duplicate_probability > 0 or self.timing_jitter_ms > 0
                or self.reset_interval_s > 0)


@dataclass(frozen=True)
class Scenario:
    key: str
    title: str
    description: str
    motion: MotionParameters = field(default_factory=MotionParameters)
    faults: FaultInjection = field(default_factory=FaultInjection)
    default_seed: int = 42


SCENARIOS: dict[str, Scenario] = {
    s.key: s for s in (
        Scenario(
            key="rest_calibration",
            title="Rest / calibration",
            description="Hand still in neutral position, no grip. Used for baseline and bias checks.",
            motion=MotionParameters(wrist_enabled=False, grip_enabled=False),
        ),
        Scenario(
            key="flexion_extension_slow",
            title="Slow flexion / extension",
            description="Slow wrist flexion and extension cycles without grip.",
            motion=MotionParameters(grip_enabled=False, speed=0.7),
        ),
        Scenario(
            key="flexion_extension_fast",
            title="Fast flexion / extension",
            description="Faster wrist flexion and extension cycles without grip.",
            motion=MotionParameters(grip_enabled=False, speed=1.8),
        ),
        Scenario(
            key="grip_release",
            title="Grip and release",
            description="Repeated squeeze-hold-release cycles with the wrist still.",
            motion=MotionParameters(wrist_enabled=False),
        ),
        Scenario(
            key="combined_exercise",
            title="Combined wrist + grip",
            description="Grip synchronised with wrist flexion, grip delayed by 150 ms.",
            motion=MotionParameters(grip_follows_wrist=True, grip_lag_s=0.15),
        ),
        Scenario(
            key="tremor_like_oscillation",
            title="Tremor-like oscillation",
            description="Combined exercise with an added 6 Hz, 1.5 deg synthetic oscillation.",
            motion=MotionParameters(grip_follows_wrist=True, tremor_enabled=True,
                                    tremor_frequency_hz=6.0, tremor_amplitude_deg=1.5),
        ),
        Scenario(
            key="faulty_link",
            title="Faulty link test",
            description="Combined exercise with 2% lost, 1% corrupted and 0.5% duplicated packets.",
            motion=MotionParameters(grip_follows_wrist=True),
            faults=FaultInjection(drop_probability=0.02, corrupt_probability=0.01,
                                  duplicate_probability=0.005),
        ),
        Scenario(
            key="unstable_timing",
            title="Unstable device timing",
            description="Combined exercise with 4 ms timestamp jitter (tests timing warnings).",
            motion=MotionParameters(grip_follows_wrist=True),
            faults=FaultInjection(timing_jitter_ms=4.0),
        ),
        Scenario(
            key="device_reset",
            title="Device reset test",
            description="Combined exercise; the simulated ESP32 reboots every 15 s.",
            motion=MotionParameters(grip_follows_wrist=True),
            faults=FaultInjection(reset_interval_s=15.0),
        ),
    )
}

DEFAULT_SCENARIO_KEY = "combined_exercise"


def get_scenario(key: str) -> Scenario:
    try:
        return SCENARIOS[key]
    except KeyError:
        raise ValueError(f"unknown scenario '{key}'. Available: {', '.join(SCENARIOS)}") from None


# Motion parameters a user may override through the API / dashboard, with allowed ranges.
CUSTOMISABLE_MOTION_FIELDS: dict[str, tuple[float, float]] = {
    "speed": (0.2, 3.0),
    "grip_intensity": (0.0, 1.0),
    "flexion_deg": (0.0, 80.0),
    "extension_deg": (0.0, 70.0),
    "hold_time_s": (0.0, 5.0),
    "rest_time_s": (0.0, 10.0),
    "tremor_frequency_hz": (1.0, 20.0),
    "tremor_amplitude_deg": (0.0, 10.0),
    "noise_scale": (0.0, 5.0),
}
CUSTOMISABLE_FLAGS = ("tremor_enabled",)


def customise_scenario(scenario: Scenario, **overrides: Any) -> Scenario:
    """Return a copy of the scenario with user-selected motion overrides applied.

    Unknown keys or values outside the allowed ranges raise ValueError.
    None values are ignored.
    """
    changes: dict[str, Any] = {}
    for key, value in overrides.items():
        if value is None:
            continue
        if key in CUSTOMISABLE_FLAGS:
            changes[key] = bool(value)
        elif key in CUSTOMISABLE_MOTION_FIELDS:
            low, high = CUSTOMISABLE_MOTION_FIELDS[key]
            if not low <= float(value) <= high:
                raise ValueError(f"{key}={value} outside allowed range [{low}, {high}]")
            changes[key] = float(value)
        else:
            raise ValueError(f"'{key}' cannot be customised")
    if not changes:
        return scenario
    return replace(scenario, motion=replace(scenario.motion, **changes))


def scenario_to_dict(scenario: Scenario) -> dict:
    """Full parameter set of a scenario (stored in recording headers)."""
    return {
        "key": scenario.key,
        "motion": {f.name: getattr(scenario.motion, f.name) for f in fields(scenario.motion)},
        "faults": {f.name: getattr(scenario.faults, f.name) for f in fields(scenario.faults)},
    }


def list_scenarios() -> list[dict]:
    return [{"key": s.key, "title": s.title, "description": s.description,
             "default_seed": s.default_seed, "faults": s.faults.enabled}
            for s in SCENARIOS.values()]
