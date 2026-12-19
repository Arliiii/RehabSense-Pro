/**
 * LiveSocket: client for the /ws/live WebSocket (protocol "rehabsense-ws" v1).
 *
 * - Automatic reconnection with exponential back-off (1 s ... 8 s).
 * - Round-trip time (RTT) measurement: a JSON ping every 2 s; the server echoes
 *   our timestamp, so RTT = now - client_time (no clock synchronisation needed).
 * - Stale-link detection: the server sends at least a heartbeat every 5 s.
 *   If nothing arrives for 12 s the connection is considered dead and reopened
 *   (this catches "half-open" connections, e.g. after a laptop sleeps).
 * - Message loss detection: every server message carries a per-client "seq".
 *   A gap in "seq" means the server dropped messages for this client because
 *   the browser could not keep up (backpressure).
 * - Traffic statistics (messages/s, KB/s, samples/s) reported once per second.
 */

const RECONNECT_MIN_MS = 1000;
const RECONNECT_MAX_MS = 8000;
const PING_INTERVAL_MS = 2000;
const STALE_TIMEOUT_MS = 12000;
const RTT_WINDOW = 10;

export class LiveSocket {
    constructor({ onMessage, onConnectionChange, onStats }) {
        this.onMessage = onMessage;
        this.onConnectionChange = onConnectionChange;
        this.onStats = onStats || (() => {});
        this.socket = null;
        this.reconnectDelay = RECONNECT_MIN_MS;
        this.timers = [];
        this.pingId = 0;
        this.desiredRate = null;
        this.stats = {
            connected: false, clientId: null, reconnects: 0, rttMs: null, rttValues: [],
            lostMessages: 0, totalMessages: 0, messagesPerSecond: 0, kbPerSecond: 0,
            samplesPerSecond: 0, serverLatencyMs: null, rateHz: null,
        };
        this._lastSeq = 0;
        this._lastMessageAt = 0;
        this._window = { messages: 0, bytes: 0, samples: 0 };
        this._everConnected = false;
    }

    get url() {
        const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
        return `${protocol}//${window.location.host}/ws/live`;
    }

    connect() {
        this.socket = new WebSocket(this.url);

        this.socket.addEventListener("open", () => {
            if (this._everConnected) { this.stats.reconnects += 1; }
            this._everConnected = true;
            this.reconnectDelay = RECONNECT_MIN_MS;
            this._lastSeq = 0;
            this._lastMessageAt = performance.now();
            this.stats.connected = true;
            this.onConnectionChange(true);
            this.timers.push(setInterval(() => this.ping(), PING_INTERVAL_MS));
            this.timers.push(setInterval(() => this._checkStale(), 1000));
            this.timers.push(setInterval(() => this._publishStats(), 1000));
            if (this.desiredRate) { this.setRate(this.desiredRate); }
            this.ping();
        });

        this.socket.addEventListener("message", (event) => {
            this._lastMessageAt = performance.now();
            this._window.messages += 1;
            this._window.bytes += event.data.length;
            let message;
            try {
                message = JSON.parse(event.data);
            } catch (error) {
                console.error("Invalid WebSocket message", error);
                return;
            }
            this._track(message);
            this.onMessage(message);
        });

        this.socket.addEventListener("close", () => {
            this.timers.forEach((t) => clearInterval(t));
            this.timers = [];
            this.stats.connected = false;
            this.onConnectionChange(false);
            this._publishStats();
            setTimeout(() => this.connect(), this.reconnectDelay);
            this.reconnectDelay = Math.min(this.reconnectDelay * 2, RECONNECT_MAX_MS);
        });

        this.socket.addEventListener("error", () => this.socket.close());
    }

    sendCommand(command) {
        if (this.socket && this.socket.readyState === WebSocket.OPEN) {
            this.socket.send(JSON.stringify(command));
            return true;
        }
        return false;
    }

    ping() {
        this.pingId += 1;
        this.sendCommand({
            cmd: "ping", id: this.pingId, client_time: performance.now(),
            last_rtt_ms: this.stats.rttMs,
        });
    }

    setRate(hz) {
        this.desiredRate = hz;
        return this.sendCommand({ cmd: "set_rate", hz });
    }

    _track(message) {
        if (typeof message.seq === "number") {
            if (this._lastSeq && message.seq > this._lastSeq + 1) {
                this.stats.lostMessages += message.seq - this._lastSeq - 1;
            }
            this._lastSeq = message.seq;
        }
        this.stats.totalMessages += 1;
        switch (message.type) {
            case "hello":
                this.stats.clientId = message.client_id;
                this.stats.rateHz = message.rate_hz;
                break;
            case "pong":
                if (typeof message.client_time === "number") {
                    const rtt = performance.now() - message.client_time;
                    this.stats.rttValues.push(rtt);
                    if (this.stats.rttValues.length > RTT_WINDOW) { this.stats.rttValues.shift(); }
                    this.stats.rttMs = this.stats.rttValues.reduce((a, b) => a + b, 0) / this.stats.rttValues.length;
                }
                break;
            case "ack":
                if (message.cmd === "set_rate") { this.stats.rateHz = message.rate_hz; }
                break;
            case "samples":
                this._window.samples += message.samples.length;
                if (message.latency_ms) { this.stats.serverLatencyMs = message.latency_ms.newest; }
                break;
            default:
                break;
        }
    }

    _checkStale() {
        if (performance.now() - this._lastMessageAt > STALE_TIMEOUT_MS && this.socket) {
            console.warn("WebSocket stale - reconnecting");
            this.socket.close();
        }
    }

    _publishStats() {
        this.stats.messagesPerSecond = this._window.messages;
        this.stats.kbPerSecond = this._window.bytes / 1024;
        this.stats.samplesPerSecond = this._window.samples;
        this._window = { messages: 0, bytes: 0, samples: 0 };
        this.onStats({ ...this.stats });
    }
}
