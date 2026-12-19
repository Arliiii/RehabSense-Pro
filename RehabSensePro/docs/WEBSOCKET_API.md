# RehabSense Pro — WebSocket API (`/ws/live`)

Protocol name `rehabsense-ws`, version 1. Introduced in Phase 3.
All messages are JSON text frames. Server → client messages always carry
`type`, `seq` (per-client counter starting at 1) and `server_time` (Unix ms).

## 1. Connection lifecycle

1. Client opens `ws://127.0.0.1:8000/ws/live`.
2. Server sends `hello`, then the current `status`.
3. Server streams `samples` (every 40 ms), `status` (every 1 s), `events`
   (when something happens) and `heartbeat` (every 5 s).
4. Client may send commands at any time (section 3).
5. If the client receives nothing for 12 s it treats the link as stale,
   closes it and reconnects with exponential back-off (dashboard behaviour).

```json
{"type":"hello","protocol":"rehabsense-ws","version":1,"server_version":"0.3.0",
 "client_id":"c3","channels":["samples","status","events"],
 "rates_hz":[100,50,25,10],"rate_hz":100,"heartbeat_interval_s":5.0,"seq":1,"server_time":...}
```

## 2. Server → client messages

| type | channel | content |
|---|---|---|
| `hello` | always | protocol info, client id, allowed rates |
| `samples` | samples | `samples` (list of processed samples), `latency_ms` {`oldest`,`newest`} |
| `status` | status | acquisition state, rates, link quality, `pipeline_latency_ms` |
| `events` | events | gaps, resets, device info, log lines, recording events |
| `heartbeat` | always | `clients` (number of connected clients) |
| `pong` | always | answer to `ping`, echoes `id` and `client_time` |
| `ack` | always | confirms `set_rate` / `subscribe` |
| `error` | always | `message` describing a rejected command |

`latency_ms` measures the time from the moment the raw line arrived at the server to
the moment the batch was handed to the client queues (parsing, sequence check,
filtering and the 40 ms batching window). Network time is not included; use the
ping RTT for that.

## 3. Client → server commands

| command | example | reply |
|---|---|---|
| `ping` | `{"cmd":"ping","id":7,"client_time":1234.5,"last_rtt_ms":1.8}` | `pong` |
| `set_rate` | `{"cmd":"set_rate","rate_hz":25}` | `ack` or `error` |
| `subscribe` | `{"cmd":"subscribe","channels":["status","events"]}` | `ack` or `error` |
| `get_status` | `{"cmd":"get_status"}` | `status` |
| (plain text) | `ping` | `pong` (Phase 1 compatibility) |

- `last_rtt_ms` is optional; the server stores it so `GET /api/connections` can show
  the round-trip time each client measured.
- Commands longer than 2048 bytes, non-object JSON and unknown commands get `error`.
- The connection stays open after an error.

## 4. Sequence numbers and loss detection

`seq` increases by exactly 1 for every message queued to that client. A gap in
`seq` on the client side means the server dropped messages for that client
(backpressure, section 5). The dashboard counts these as "lost messages".

## 5. Backpressure (slow clients)

Each client has its own bounded queue (`client_queue_size`, default 100 messages ≈ 4 s
of data) and its own sender task. If a client stops reading, its queue fills and the
**oldest** message is dropped to make room for the newest one. Other clients and the
acquisition loop are never blocked. A send that takes longer than 5 s, or any send
error, disconnects that client.

Note: operating-system TCP buffers absorb short pauses, so a client that pauses only
briefly may lose nothing. The drop-oldest behaviour is proven by
`tests/test_broadcaster.py`.

## 6. Display rate (decimation)

Processing always runs at the full device rate (100 Hz). `set_rate` only changes how
many processed samples are **sent to that client**: 100, 50, 25 or 10 Hz. Samples are
selected with a phase accumulator so the spacing stays even (25 Hz → every 4th sample,
0.04 s apart).

The display stream is decimated **without** an extra anti-aliasing filter. The samples are
already low-pass filtered at 15 Hz, so at 50 Hz and 100 Hz nothing aliases; at 25 Hz and
10 Hz fast components (e.g. tremor-like oscillation above 5 Hz) can appear at a wrong
frequency in the plot. Never run analysis (FFT, ROM, repetitions) on a decimated display
stream — analysis runs on the server at the full rate.

## 7. Monitoring

- `GET /api/connections` lists every client: id, channels, rate, queued, sent, dropped,
  bytes, last RTT, user agent.
- `tools\ws_monitor.py` opens 1–50 test clients and prints messages/s, samples/s,
  KB/s, RTT, server latency and lost messages; `--slow` makes one client stop reading
  for 8 s.
