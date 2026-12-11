import Alpine from "alpinejs";

export function initializeInteractions() {
  // Run Settings stays mounted across New Chat and conversation switches, so
  // aim each save at the conversation currently shown, not the one first loaded.
  document.body.addEventListener("htmx:configRequest", (event) => {
    if (!event.detail.elt.matches?.(".settings-form")) return;
    const url = document.getElementById("conversation-region")?.dataset.settingsUrl;
    if (url) event.detail.path = url;
  });

  document.addEventListener("click", (event) => {
    const toggle = event.target.closest?.("[data-source-toggle]");
    if (!toggle) return;
    const panel = document.getElementById(toggle.dataset.sourceToggle);
    if (!panel) return;
    const open = panel.hidden;
    panel.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
    if (open) panel.querySelector("input[type=file]")?.focus({ preventScroll: true });
  });

  document.addEventListener("click", (event) => {
    const trigger = event.target.closest?.("[data-inspect-trigger]");
    if (!trigger) return;
    const inspector = document.getElementById(trigger.dataset.inspectTarget);
    if (!inspector) return;
    const open = trigger.dataset.inspectOpen === "true" && !inspector.hidden;
    if (open) {
      event.preventDefault();
      event.stopPropagation();
      inspector.hidden = true;
      inspector.replaceChildren();
      trigger.dataset.inspectOpen = "false";
      trigger.setAttribute("aria-expanded", "false");
      trigger.setAttribute("title", `Inspect ${trigger.dataset.inspectTitle || "source"}`);
      trigger.setAttribute("aria-label", `Inspect ${trigger.dataset.inspectTitle || "source"}`);
      trigger.textContent = "View";
      return;
    }
    inspector.hidden = false;
    trigger.dataset.inspectOpen = "true";
    trigger.setAttribute("aria-expanded", "true");
    trigger.setAttribute("title", `Hide ${trigger.dataset.inspectTitle || "source"}`);
    trigger.setAttribute("aria-label", `Hide ${trigger.dataset.inspectTitle || "source"}`);
    trigger.textContent = "Hide";
  }, true);

  document.addEventListener("click", (event) => {
    const close = event.target.closest?.("[data-inspector-close]");
    if (!close) return;
    const inspector = close.closest(".knowledge-inspector");
    if (!inspector) return;
    inspector.hidden = true;
    inspector.replaceChildren();
  });

  document.addEventListener("click", (event) => {
    const source = event.target.closest?.("[data-evidence-target]");
    if (!source) return;
    const evidence = document.getElementById(source.dataset.evidenceTarget);
    if (!evidence) return;
    event.preventDefault();
    evidence.closest("details")?.setAttribute("open", "");
    evidence.scrollIntoView({ behavior: "smooth", block: "nearest" });
  });

  document.addEventListener("submit", (event) => {
    const form = event.target.closest?.("form[data-confirm-action]");
    if (form && !window.confirm(form.dataset.confirmAction)) event.preventDefault();
  });

  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-explore-question]");
    if (!button) return;
    const prompt = document.getElementById("prompt");
    if (!prompt) return;
    if (prompt.value.trim()) {
      window.dispatchEvent(new CustomEvent("groundedchat:notify", { detail: { message: "Composer already contains a draft." } }));
      prompt.focus({ preventScroll: true });
      return;
    }
    prompt.value = button.dataset.exploreQuestion || button.textContent.trim();
    prompt.dispatchEvent(new Event("input", { bubbles: true }));
    prompt.focus({ preventScroll: true });
  });

  document.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-copy-target]");
    if (!button) return;
    const target = document.getElementById(button.dataset.copyTarget);
    const label = button.querySelector("span");
    const originalLabel = button.dataset.copyLabel || label?.textContent || "Copy";
    if (!target || !navigator.clipboard) return;
    try {
      await navigator.clipboard.writeText(target.innerText);
      if (label) label.textContent = "Copied";
      window.setTimeout(() => { if (label) label.textContent = originalLabel; }, 1400);
    } catch {
      if (label) label.textContent = "Copy unavailable";
    }
  });

  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-edit-message]");
    if (!button) return;
    const target = document.getElementById(button.dataset.editMessage);
    const prompt = document.getElementById("prompt");
    if (!target || !prompt) return;
    prompt.value = target.innerText.trim();
    prompt.dispatchEvent(new Event("input", { bubbles: true }));
    prompt.focus({ preventScroll: true });
    document.getElementById("composer-region")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    window.dispatchEvent(new CustomEvent("groundedchat:notify", { detail: { message: "Edit the message in the composer, then Send." } }));
  });

  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-audio-target]");
    if (!button) return;
    const audio = document.getElementById(button.dataset.audioTarget);
    if (!audio) return;
    const start = Number(button.dataset.audioStart || 0);
    const playFromTimestamp = () => {
      audio.currentTime = Number.isFinite(start) ? Math.max(0, start) : 0;
      audio.play().catch(() => {});
    };
    if (audio.readyState < 1) {
      audio.addEventListener("loadedmetadata", playFromTimestamp, { once: true });
      audio.load();
    } else playFromTimestamp();
  });

  document.addEventListener("keydown", (event) => {
    if (!(event.target instanceof HTMLTextAreaElement) || event.key !== "Enter") return;
    if (event.isComposing || event.shiftKey || event.altKey) return;
    // The composer sends on Enter; other textareas keep Enter for new lines.
    if (event.target.id === "prompt" || event.ctrlKey || event.metaKey) {
      event.preventDefault();
      event.target.form?.requestSubmit();
    }
  });

  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-select-knowledge-base]");
    const select = document.getElementById("knowledge-source");
    if (!button || !select) return;
    select.value = button.dataset.selectKnowledgeBase;
    select.dispatchEvent(new Event("change", { bubbles: true }));
  });

  window.addEventListener("groundedchat:conversation-renamed", (event) => {
    const detail = event.detail || {};
    const appShell = document.getElementById("app-shell");
    const activeConversationId = appShell?.dataset?.conversationId || "";
    if (String(detail.conversationId) !== activeConversationId) return;
    const header = document.getElementById("conversation-header-title");
    if (header) header.textContent = detail.title;
    document.title = `${detail.title} · GroundedChat`;
  });

  window.addEventListener("groundedchat:conversation-created", (event) => {
    const detail = event.detail || {};
    const appShell = document.getElementById("app-shell");
    if (!appShell || !detail.conversationId) return;
    appShell.dataset.conversationId = String(detail.conversationId);
    const shell = Alpine.$data(appShell);
    if (shell) shell.conversationId = String(detail.conversationId);
  });
}
