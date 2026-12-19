# RehabSense Pro — Recording File Format (v1)

**Code reference:** `rehabsense/storage/recordings.py`
**Location:** `data\recordings\<id>.jsonl`

A recording stores the **raw** text lines received from a data source, so it can be
replayed later through the same parser and processing pipeline as live data
(see `ReplaySource`). Real ESP32 recordings (Phase 11) use the same format.

## Structure

JSON Lines: one JSON object per line, UTF-8, LF line endings.

```
{"type":"header","format":"rehabsense-recording","format_version":1, ...}
{"t":0.0,"line":"RehabSense simulator ready (scenario=combined_exercise, seed=42)"}
{"t":0.0,"line":"{\"v\":1,\"type\":\"hello\",...}"}
{"t":0.0101,"line":"{\"v\":1,\"timestamp_ms\":1500,\"sequence\":0,...}","truth":{...}}
...
{"type":"footer","entries":6002,"duration_s":59.99,"has_truth":true,"reason":"stopped_by_user","closed_at":"..."}
```

### Header

| Key | Meaning |
|---|---|
| `format`, `format_version` | Always `rehabsense-recording`, `1` |
| `created_at` | Local time when recording started (ISO 8601) |
| `app_version` | RehabSense Pro version that wrote the file |
| `protocol_version` | Sensor protocol version (`docs/PROTOCOL.md`) |
| `sample_rate_hz` | Nominal sample rate |
| `is_simulated` | `true` for simulator data — replays stay labelled as simulated |
| `label` | Optional user label |
| `source` | Source description; for the simulator includes `scenario`, `seed` and the full `parameters` (motion + faults) |

### Entries

| Key | Meaning |
|---|---|
| `t` | Seconds since recording start (host arrival time; used for replay pacing) |
| `line` | The received line exactly as text: data packets, hello, log lines **and corrupted lines** |
| `truth` | Optional simulator ground truth at that sample: `t`, `wrist_angle_deg`, `wrist_velocity_dps`, `grip_force_n`. Never present for real hardware. |

Signal processing never uses `t`; it uses the device `timestamp_ms` inside `line`.

### Footer

Written when the recording is closed. `reason` is one of `stopped_by_user`,
`acquisition_stopped`, `source_finished`, `source_error`, `max_duration_reached`, `generated`.
A file without footer (e.g. after a crash) is still readable and is shown as *incomplete*.

## File names

`YYYYMMDD_HHMMSS_<source>[_<scenario>][_<label>].jsonl` — only letters, digits, `_` and `-`
(safe on Windows). Recording ids are validated against `^[A-Za-z0-9][A-Za-z0-9_-]{0,119}$`.

## Size

About 280 bytes per sample with ground truth: 100 Hz → ~1.7 MB per minute.
Recordings stop automatically after 30 minutes (`config.py`, `RecordingConfig`).
