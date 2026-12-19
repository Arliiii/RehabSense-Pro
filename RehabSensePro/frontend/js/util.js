/** Small helpers shared by all dashboard modules. */

export const $ = (id) => document.getElementById(id);

export function escapeHtml(text) {
    return String(text ?? "").replace(/[&<>"']/g, (c) => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    })[c]);
}

/** Format a number with a fixed number of digits; "—" for null/undefined. */
export function fmt(value, digits = 1, unit = "") {
    if (value === null || value === undefined || Number.isNaN(value)) { return "—"; }
    if (typeof value !== "number") { return `${value}${unit}`; }
    return `${value.toFixed(digits)}${unit}`;
}

export function formatBytes(bytes) {
    if (bytes < 1024) { return `${bytes} B`; }
    if (bytes < 1024 * 1024) { return `${(bytes / 1024).toFixed(1)} KB`; }
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function formatDuration(seconds) {
    if (seconds === null || seconds === undefined) { return "—"; }
    const m = Math.floor(seconds / 60);
    const s = Math.floor(seconds % 60);
    return `${m}:${String(s).padStart(2, "0")}`;
}

export function formatDate(iso) {
    return iso ? iso.replace("T", " ").slice(0, 16) : "—";
}

export function showMessage(target, text, isError = false) {
    const el = typeof target === "string" ? $(target) : target;
    if (!el) { return; }
    el.textContent = text;
    el.className = `form-message${isError ? " error" : ""}`;
}

export function setBadge(element, cls, html) {
    element.className = `badge ${cls}`;
    element.innerHTML = html;
}

export function setRows(tableId, rows) {
    $(tableId).querySelector("tbody").innerHTML = rows
        .map(([k, v]) => `<tr><td>${escapeHtml(k)}</td><td>${v}</td></tr>`).join("");
}

export function addLogItem(listId, text, kind = "", maxItems = 60) {
    const list = $(listId);
    if (!list) { return; }
    if (list.firstElementChild && list.firstElementChild.classList.contains("muted")) {
        list.innerHTML = "";
    }
    const item = document.createElement("li");
    item.className = kind;
    item.innerHTML = `<time>${new Date().toLocaleTimeString()}</time>${escapeHtml(text)}`;
    list.prepend(item);
    while (list.children.length > maxItems) { list.lastElementChild.remove(); }
}

/** Run an async action with a disabled button and an error message. */
export async function withButton(button, messageTarget, action) {
    try {
        if (button) { button.disabled = true; }
        return await action();
    } catch (error) {
        showMessage(messageTarget, error.message, true);
        return undefined;
    } finally {
        if (button) { button.disabled = false; }
    }
}
