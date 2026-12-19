# RehabSense Pro — ESP32 Communication Protocol

**Protocol version:** 1 · **Status:** draft for agreement between software and hardware
**Code reference:** `rehabsense/protocol/schema.py`, `parser.py`, `sequence.py`

This document is the contract between the ESP32 firmware and the RehabSense Pro
software. The software's simulator produces exactly the same messages, so the
whole application can be developed and tested without hardware.

---

## 1. Overview

| Item | Value |
|---|---|
| Direction (v1) | One-way: ESP32 → PC |
| Transport | USB serial (the ESP32 dev board's USB-UART bridge) **or WiFi/TCP** (section 3b) — identical lines |
| Baud rate (USB) | **460800**, 8 data bits, no parity, 1 stop bit (8N1), no flow control |
| WiFi | TCP; ESP32 server on port **3333** (recommended) or ESP32 client to the PC on port **5005** |
| Encoding | UTF-8 / ASCII |
| Framing | Newline-delimited JSON (NDJSON): one JSON object per line, terminated by `\n` (`\r\n` also accepted) |
| Sample rate | 100 Hz (one data message every 10 ms) |
| Max line length | 512 bytes including the newline |

## 2. Messages

### 2.1 Data message (100 Hz)

```json
{"v":1,"timestamp_ms":12500,"sequence":1250,"accel_x":0.12,"accel_y":0.45,"accel_z":9.72,"gyro_x":12.4,"gyro_y":2.8,"gyro_z":0.6,"fsr_raw":2450}
```

| Field | Type | Unit | Valid range | Required | Notes |
|---|---|---|---|---|---|
| `v` | int | – | `1` | optional | Protocol version. If absent, version 1 is assumed. |
| `type` | string | – | `"data"` | optional | If absent, the message is a data message. |
| `timestamp_ms` | uint32 | ms | 0 … 4 294 967 295 | yes | `millis()` at the moment the sensors were sampled. |
| `sequence` | uint32 | – | 0 … 4 294 967 295 | yes | Starts at 0 after boot, +1 for every sample. Never skip on purpose. |
| `accel_x/y/z` | number | m/s² | ±156.9 (±16 g) | yes | Converted from raw counts using the configured range. |
| `gyro_x/y/z` | number | °/s | ±2000 | yes | Converted from raw counts using the configured range. |
| `fsr_raw` | int | ADC count | 0 … 4095 | yes | 12-bit ADC reading of the FSR406 voltage divider. |

The "valid range" values are the physical maximum ranges of the MPU6050 and the
12-bit ADC. A value outside them cannot come from a working sensor and the
packet is rejected.

**Formatting rules for the firmware**
- Integers must be sent as integers (`2450`, not `2450.0` or `"2450"`).
- Recommended precision: accelerations 3 decimals, angular velocity 2 decimals.
  This keeps each line around 140–170 bytes.
- Never send `NaN`, `Infinity` or `null`. If a sensor read fails, **skip that
  sample but still increment `sequence`**. The software then sees the gap and
  handles it as a lost sample.
- No spaces are needed; key order does not matter; unknown extra keys are ignored
  (so new optional fields can be added later without breaking the software).

### 2.2 Hello message (optional, once after boot; over WiFi on every new TCP connection)

```json
{"v":1,"type":"hello","device":"rehabsense-esp32","firmware":"0.1.0","sample_rate_hz":100,"accel_range_g":4,"gyro_range_dps":500}
```

All fields except `type` are optional. The software shows this information in
the dashboard and stores it with the session.

### 2.3 Text lines

Any line that does **not** start with `{` (ESP32 boot log, `Serial.println("MPU6050 ready")`,
empty lines) is treated as a log line. It is shown in the log, not counted as an
error. Debug output is therefore allowed, but keep it rare during streaming.

## 3. Why 460800 baud (not 115200)

In 8N1 every byte costs 10 bits on the wire.

| | Value |
|---|---|
| Line size | ≈ 160 bytes |
| Rate | 100 lines/s |
| Required throughput | ≈ 16 000 bytes/s ≈ 160 000 bit/s |
| 115200 baud capacity | 11 520 bytes/s → **not enough** (data would back up and be lost) |
| 460800 baud capacity | 46 080 bytes/s → ~2.9× headroom |

If the board's USB-UART chip cannot do 460800 reliably, 230400 is the minimum
acceptable fallback (~1.4× headroom). Boards with native USB (ESP32-S2/S3/C3 USB CDC)
ignore the baud rate; any value works there.

## 3b. WiFi transport (TCP)

The lines are byte-for-byte the same as over USB; the software runs them through the
same `PacketParser`. Only the way the bytes arrive changes.

| Mode | ESP32 firmware | Dashboard (Hardware → WiFi) | Firewall on the PC |
|---|---|---|---|
| **PC connects to ESP32** (recommended) | `LINK_WIFI_SERVER`: TCP server on port 3333, mDNS name `rehabsense.local` | address = ESP32 IP (printed on the Serial Monitor) or `rehabsense.local`, port 3333 | not needed (outgoing connection) |
| ESP32 connects to PC | `LINK_WIFI_CLIENT`: connects to `PC_IP:5005`, retries every 2 s | "ESP32 connects to PC" shows the PC's addresses; listen on 5005 | inbound rule for TCP 5005 (`wifi_firewall.bat`, as administrator) |

**Why TCP, not UDP:** 100 lines/s × ~150 bytes ≈ 15 KB/s is tiny for WiFi. TCP
delivers every line once and in order; UDP would drop or reorder datagrams silently on a
busy network and needs a firewall rule in every mode. A WebSocket would add framing and
a library on the ESP32 without any benefit for a one-way stream.

**Why the PC connects to the ESP32 by default:** an outgoing connection needs no
Windows Firewall rule, and the firmware does not need the PC's IP address, which
changes whenever DHCP assigns a new one.

Rules:

1. On every new TCP connection the ESP32 sends the hello message first.
2. One connection at a time. In server mode a new connection replaces the old one
   (the PC reconnected after a drop-out).
3. `sequence` and `timestamp_ms` continue across reconnects (they are **not** reset), so
   samples taken while the link was down appear as lost packets, not as a device reset.
4. Disable WiFi power save (`WiFi.setSleep(false)`) and Nagle (`setNoDelay(true)`);
   otherwise lines arrive in bursts with 100–300 ms delays.
5. The device timestamp is the time base on the PC. WiFi latency jitter therefore
   changes only *when* a line arrives, never the measured angles, frequencies or lags.
6. The ESP32 supports **2.4 GHz** networks only. Campus/enterprise WiFi (e.g. eduroam)
   usually blocks device-to-device traffic: use a phone hotspot or a separate router.

Software side: no bytes for **3 s** → the connection is closed and re-opened (a vanished
peer is otherwise not noticed by TCP for minutes); TCP keep-alive is enabled as well.

## 4. Firmware requirements and recommendations

1. **Fixed-rate sampling.** Use a timer or a `micros()`-based scheduler
   (`next += 10000; wait until micros() >= next`), not `delay(10)`.
   `delay(10)` plus read and print time gives less than 100 Hz and drifts.
2. **Timestamp at sampling time.** Read `millis()` right when the sensors are read,
   not when the line is printed.
3. **MPU6050 settings (recommended, please confirm):** accelerometer ±4 g,
   gyroscope ±500 °/s, digital low-pass filter (DLPF) ≈ 44 Hz (anti-aliasing
   below the 50 Hz Nyquist frequency of 100 Hz sampling). Report the chosen
   ranges in the hello message.
4. **Unit conversion on the ESP32.** Send m/s² and °/s, not raw counts:
   `accel_ms2 = raw / LSB_per_g * 9.80665`, `gyro_dps = raw / LSB_per_dps`
   (±4 g → 8192 LSB/g; ±500 °/s → 65.5 LSB/(°/s)).
5. **Do not apply additional filtering or bias correction** in firmware for v1.
   The software performs calibration and filtering so that the raw behaviour is
   visible and documented.
6. **FSR406 circuit.** Voltage divider into an ADC1 pin (ADC2 conflicts with Wi-Fi).
   Please report the fixed resistor value; FSR readings are **relative pressure**
   unless calibrated with known forces.
7. **Axis orientation.** Please send a photo/drawing of how the MPU6050 board is
   mounted on the hand. The software maps board axes to anatomical axes in
   `config.py`; the firmware should send board axes unchanged.

## 5. Validation rules (software side)

Applied to every line, in this order (`PacketParser`):

| # | Check | On failure |
|---|---|---|
| 1 | Line length ≤ 512 bytes | `line_too_long` (corrupt) |
| 2 | Line starts with `{` | treated as log line (not an error) |
| 3 | Valid JSON; `NaN`/`Infinity` rejected | `invalid_json` (corrupt) |
| 4 | Top-level value is an object | `not_an_object` (corrupt) |
| 5 | `v` absent or a supported integer | `unsupported_version` |
| 6 | `type` absent, `"data"` or `"hello"` | `unknown_type` |
| 7 | All required fields present | `missing_field` |
| 8 | Correct types (int vs number; booleans rejected) | `invalid_type` |
| 9 | Value within physical range | `out_of_range` |

Rejected lines are counted in the link statistics and discarded. They never
reach the signal-processing code.

## 6. Sequence and timestamp handling

Applied to every valid data packet (`SequenceTracker`). Let `Δseq = sequence − previous sequence`.

| Case | Meaning | Software action |
|---|---|---|
| first packet | stream start | accept, device time = 0 |
| `Δseq = 1` | normal | accept |
| `Δseq > 1` | `Δseq − 1` packets lost | accept, count lost packets, report gap |
| `Δseq = 0` | duplicate | drop |
| `Δseq < 0` | ESP32 restarted (serial cannot reorder bytes) | start a new stream segment, reset filters, log `device_reset` event |
| uint32 wrap (max → 0) | counter overflow (~497 days at 100 Hz) | treated as normal `Δseq = 1` |

**Timestamps**
- The device timestamp is the authoritative time base for all signal processing.
  The PC arrival time is used only for link statistics, because USB delivers data
  in bursts.
- Expected timestamp step = `Δseq × 10 ms`. A deviation larger than ±5 ms is
  counted as a timing warning (the sample is still used).
- `millis()` wraps after ~49.7 days; the software unwraps it so time is continuous.

**Gaps in processing** (implemented in later phases)
- Gaps of ≤ 5 missing samples (≤ 50 ms) are filled by linear interpolation;
  interpolated samples are flagged and never stored as measured data.
- Longer gaps: filters are reset, analysis windows that contain the gap are
  discarded, and a `gap` event is stored with the session.

## 7. Connection handling (software side)

- After the COM port is opened, the first (possibly partial) line is always discarded.
  Many ESP32 boards reset when the port opens; boot text is handled as log lines.
- No valid packet for 1 s → state `stalled`.
- Port disappears (cable unplugged) → state `disconnected`, reconnect attempt every 2 s.
- WiFi: no bytes for 3 s → connection re-opened; connect/accept retried every 2 s.
- Link quality shown in the dashboard: `accepted / (accepted + lost) × 100 %`.

## 8. Versioning

- Adding a new **optional** field does not change the version (unknown keys are ignored).
- Renaming/removing a field or changing a unit increases `v`. The software rejects
  versions it does not support, with a clear error message, instead of misreading data.
- Possible v2 extension: PC → ESP32 commands (`{"cmd":"start"}`, `{"cmd":"stop"}`, `{"cmd":"set_rate","hz":100}`).

## 9. Quick checklist for the hardware developer

- [ ] 460800 baud, one JSON object per line, `\n` terminated
- [ ] All 9 required fields, correct units, integers as integers
- [ ] `sequence` starts at 0, +1 per sample (also when a read fails)
- [ ] `timestamp_ms` = `millis()` at sampling time
- [ ] Stable 100 Hz with timer/`micros()` scheduling
- [ ] Hello message after boot (optional but recommended)
- [ ] MPU6050 range and DLPF settings reported
- [ ] FSR divider resistor value and sensor mounting photo shared
- [ ] WiFi: `LINK_MODE`, `WIFI_SSID`, `WIFI_PASSWORD` set (2.4 GHz); IP address from the Serial Monitor sent to the software developer
