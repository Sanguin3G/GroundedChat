import { restoreProcessState, restoreSidebarState } from "./disclosures.js";

let activeHtmxRequest = null;

function requestAction(element) {
  return element?.dataset?.chatAction || activeHtmxRequest?.action || "unknown";
}

function settingsStatus(form) {
  return form.querySelector("#settings-save-status");
}

export function syncExplorationControl(form) {
  const strategy = form.querySelector("#rag-strategy");
  const checkbox = form.querySelector("#exploration-enabled");
  const hint = form.querySelector("[data-exploration-hint]");
  if (!strategy || !checkbox) return;
  const available = ["balanced", "hybrid"].includes(strategy.value);
  if (!available) checkbox.checked = false;
  checkbox.disabled = !available;
  checkbox.setAttribute("aria-disabled", String(!available));
  if (hint) hint.textContent = available ? "Discover topics and suggested questions" : "Unavailable in Strict mode";
}

export function initializeSettingsForms() {
  document.querySelectorAll('form[data-chat-action="settings"]').forEach(syncExplorationControl);
}

function restoreHtmxControls(element) {
  element.querySelectorAll("[data-chat-was-enabled]").forEach((control) => {
    control.disabled = control.dataset.chatWasEnabled !== "false" ? false : true;
    delete control.dataset.chatWasEnabled;
  });
}

export function initializeHtmxLifecycle() {
  document.addEventListener("change", (event) => {
    const form = event.target.closest?.('form[data-chat-action="settings"]');
    if (form) syncExplorationControl(form);
  });
  document.addEventListener("focusout", (event) => {
    const form = event.target.closest?.('form[data-chat-action="settings"]');
    if (form) syncExplorationControl(form);
  });

  document.addEventListener("htmx:beforeRequest", (event) => {
    const element = event.detail.elt;
    if (!(element instanceof HTMLElement)) return;
    activeHtmxRequest = {
      action: element.dataset.chatAction || "unknown",
      conversationId: element.dataset.conversationId || "",
    };
    element.classList.add("is-submitting");
    if (element.dataset.chatAction === "settings") {
      element.setAttribute("aria-busy", "true");
      const status = settingsStatus(element);
      if (status) status.textContent = "Saving...";
    } else {
      element.querySelectorAll("button, select, textarea, input[type=file]").forEach((control) => {
        control.dataset.chatWasEnabled = control.disabled ? "false" : "true";
        control.disabled = true;
      });
    }
    window.dispatchEvent(new CustomEvent("groundedchat-before-request", { detail: { element } }));
  });

  document.addEventListener("htmx:afterRequest", (event) => {
    const element = event.detail.elt;
    if (!(element instanceof HTMLElement)) return;
    element.classList.remove("is-submitting");
    const action = requestAction(element);
    const headerResult = event.detail.xhr?.getResponseHeader("X-GroundedChat-Result");
    const result = headerResult || (event.detail.successful ? "success" : "error");
    if (action === "settings") {
      element.removeAttribute("aria-busy");
      const status = settingsStatus(element);
      if (status) status.textContent = result === "success" ? "Saved" : "Unable to save";
    } else restoreHtmxControls(element);
    const detail = {
      action,
      conversationId: element.dataset.conversationId || activeHtmxRequest?.conversationId || "",
      result,
      successful: event.detail.successful,
    };
    window.dispatchEvent(new CustomEvent("groundedchat-request-result", { detail }));
    if (action === "send" && result === "success") {
      window.dispatchEvent(new CustomEvent("groundedchat-message-complete", { detail: { conversationId: element.dataset.conversationId || "" } }));
    }
  });

  document.addEventListener("htmx:afterSettle", (event) => {
    const element = event.detail.elt;
    if (!(element instanceof HTMLElement)) return;
    const action = requestAction(element);
    initializeSettingsForms();
    restoreSidebarState();
    restoreProcessState();
    window.dispatchEvent(new CustomEvent("groundedchat-after-settle", {
      detail: { action, conversationId: element.dataset.conversationId || activeHtmxRequest?.conversationId || "" },
    }));
    activeHtmxRequest = null;
  });
}
