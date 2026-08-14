import {
  PROCESS_STATE_KEY_PREFIX,
  SIDEBAR_STATE_KEY,
} from "./constants.js";

function readSessionObject(key) {
  try { return JSON.parse(sessionStorage.getItem(key) || "{}"); }
  catch { return {}; }
}

function writeSessionObject(key, value) {
  sessionStorage.setItem(key, JSON.stringify(value));
}

function conversationProcessKey() {
  const conversationId = document.querySelector("#message-scroll")?.dataset.conversationId;
  return `${PROCESS_STATE_KEY_PREFIX}${conversationId || "unknown"}:process-open`;
}

export function restoreProcessState() {
  const openMessages = readSessionObject(conversationProcessKey());
  document.querySelectorAll("details[data-process-message-id]").forEach((details) => {
    details.open = openMessages[String(details.dataset.processMessageId)] === true;
  });
}

export function restoreSidebarState() {
  const stored = readSessionObject(SIDEBAR_STATE_KEY);
  document.querySelectorAll("details[data-sidebar-section]").forEach((details) => {
    const section = details.dataset.sidebarSection;
    if (Object.prototype.hasOwnProperty.call(stored, section)) details.open = stored[section] === true;
  });
}

export function persistDisclosureState(event) {
  const details = event.target;
  if (!(details instanceof HTMLDetailsElement)) return;
  if (details.matches("details[data-process-message-id]")) {
    const state = readSessionObject(conversationProcessKey());
    state[String(details.dataset.processMessageId)] = details.open;
    writeSessionObject(conversationProcessKey(), state);
  }
  if (details.matches("details[data-sidebar-section]")) {
    const state = readSessionObject(SIDEBAR_STATE_KEY);
    state[details.dataset.sidebarSection] = details.open;
    writeSessionObject(SIDEBAR_STATE_KEY, state);
  }
}
