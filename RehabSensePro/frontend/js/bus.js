/**
 * Tiny publish/subscribe event bus. main.js publishes WebSocket messages and
 * page changes; page modules subscribe to what they need:
 *   "samples"   array of processed samples (25 batches per second)
 *   "status"    acquisition status (1 per second)
 *   "analysis"  live analysis snapshot (1 per second)
 *   "events"    list of event objects (repetitions, gaps, calibration, ...)
 *   "page"      name of the page that became visible
 */
const handlers = new Map();

export const bus = {
    on(topic, handler) {
        if (!handlers.has(topic)) { handlers.set(topic, []); }
        handlers.get(topic).push(handler);
    },
    emit(topic, payload) {
        for (const handler of handlers.get(topic) || []) {
            try { handler(payload); } catch (error) { console.error(`bus handler for ${topic}`, error); }
        }
    },
};

/** Shared application state (read by several pages). */
export const store = {
    status: null,
    analysis: null,
    info: null,
    scenarios: [],
    recordings: [],
    subjects: [],
    exercises: [],
    page: "overview",
};
