import Alpine from "alpinejs";
import htmx from "htmx.org";

const THEME_KEY = "groundedchat-theme";
const DRAFT_KEY_PREFIX = "groundedchat:conversation:";
const SCROLL_KEY_SUFFIX = ":scroll";
const MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024;
const SCROLL_THRESHOLD = 120;
const SUPPORTED_ATTACHMENTS = {
  "image/png": [".png"],
  "image/jpeg": [".jpg", ".jpeg"],
  "image/webp": [".webp"],
  "application/pdf": [".pdf"],
};
let activeHtmxRequest = null;

function requestAction(element) {
  return element?.dataset?.chatAction || activeHtmxRequest?.action || "unknown";
}

function themeSwitcher() {
  return {
    theme: localStorage.getItem(THEME_KEY) || "dark",
    init() {
      this.applyTheme();
    },
    setTheme(theme) {
      this.theme = theme;
      localStorage.setItem(THEME_KEY, theme);
      this.applyTheme();
    },
    applyTheme() {
      document.documentElement.dataset.theme = this.theme;
      const meta = document.querySelector('meta[name="theme-color"]');
      if (meta) {
        meta.content = this.theme === "light" ? "#f3f0e8" : "#141413";
      }
    },
  };
}

function chatShell(config = {}) {
  return {
    conversationId: String(config.conversationId || ""),
    showJumpToLatest: false,
    hasNewResponse: false,
    notification: { message: "" },
    pendingRequest: null,
    notificationTimer: null,

    init() {
      this.$nextTick(() => {
        this.restoreScrollPosition();
        this.updateScrollState();
      });
    },

    get scrollElement() {
      return this.$refs.messageScroll;
    },

    handleScroll() {
      const scroll = this.scrollElement;
      if (!scroll) return;

      const nearBottom = this.isNearBottom();
      this.showJumpToLatest = !nearBottom;
      if (nearBottom) this.hasNewResponse = false;
      this.saveScrollPosition();
    },

    updateScrollState() {
      this.handleScroll();
    },

    isNearBottom() {
      const scroll = this.scrollElement;
      if (!scroll) return true;
      return scroll.scrollHeight - scroll.clientHeight - scroll.scrollTop <= SCROLL_THRESHOLD;
    },

    captureRequest(event) {
      const element = event.detail.element;
      const action = element?.dataset?.chatAction || "unknown";
      const scroll = this.scrollElement;
      const focusId = document.activeElement?.id || "";

      this.pendingRequest = {
        action,
        conversationId: element?.dataset?.conversationId || this.conversationId,
        wasNearBottom: this.isNearBottom(),
        scrollTop: scroll?.scrollTop || 0,
        focusId,
        result: "pending",
      };
    },

    handleRequestResult(event) {
      const detail = event.detail || {};
      if (!this.pendingRequest || this.pendingRequest.action !== detail.action) return;

      this.pendingRequest.result = detail.result;
      if (detail.action === "settings" && detail.result === "success") {
        this.notify("Run settings saved");
      }
      if (detail.action === "send" && detail.result === "error") {
        this.notify("The request could not be completed");
      }
    },

    settleRequest(event) {
      const action = event.detail?.action;
      const request = this.pendingRequest;
      if (!request || request.action !== action) return;

      this.$nextTick(() => {
        if (request.result === "success" && action === "send") {
          if (request.wasNearBottom) {
            this.scrollToLatest({ behavior: "auto" });
          } else {
            this.hasNewResponse = true;
            this.updateScrollState();
          }
          this.focusComposer(request.focusId);
        } else if (action === "settings" || request.result === "error") {
          this.restoreScroll(request.scrollTop);
          this.restoreFocus(request.focusId);
        } else if (action === "conversation") {
          this.conversationId = String(request.conversationId || this.conversationId);
          this.restoreScrollPosition();
          this.updateScrollState();
        }

        this.pendingRequest = null;
      });
    },

    focusComposer(originalFocusId) {
      if (originalFocusId && originalFocusId !== "prompt" && originalFocusId !== "send-button") return;
      const prompt = document.getElementById("prompt");
      if (prompt) prompt.focus({ preventScroll: true });
    },

    restoreFocus(focusId) {
      if (!focusId) return;
      const element = document.getElementById(focusId);
      if (element) element.focus({ preventScroll: true });
    },

    scrollToLatest({ behavior = "smooth" } = {}) {
      const scroll = this.scrollElement;
      if (!scroll) return;

      const nextBehavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "auto"
        : behavior;
      scroll.scrollTo({
        top: scroll.scrollHeight,
        behavior: nextBehavior,
      });
      this.hasNewResponse = false;
      this.$nextTick(() => this.updateScrollState());
    },

    restoreScroll(top) {
      const scroll = this.scrollElement;
      if (!scroll) return;
      scroll.scrollTo({ top: Math.max(0, top || 0), behavior: "auto" });
      this.$nextTick(() => this.updateScrollState());
    },

    scrollKey() {
      return `${DRAFT_KEY_PREFIX}${this.conversationId}${SCROLL_KEY_SUFFIX}`;
    },

    saveScrollPosition() {
      const scroll = this.scrollElement;
      if (!scroll || !this.conversationId) return;
      sessionStorage.setItem(this.scrollKey(), String(scroll.scrollTop));
    },

    restoreScrollPosition() {
      const value = sessionStorage.getItem(this.scrollKey());
      if (value !== null) this.restoreScroll(Number(value));
    },

    notify(message) {
      this.notification.message = message;
      window.clearTimeout(this.notificationTimer);
      this.notificationTimer = window.setTimeout(() => {
        this.notification.message = "";
      }, 2600);
    },
  };
}

function composerState(config = {}) {
  return {
    conversationId: String(config.conversationId || ""),
    files: [],
    clientError: "",

    init() {
      this.restoreDraft();
      this.resizeTextarea();
      this.messageCompleteHandler = (event) => {
        const detail = event.detail || {};
        if (String(detail.conversationId) !== this.conversationId) return;
        this.clearAfterSuccess();
      };
      window.addEventListener("groundedchat-message-complete", this.messageCompleteHandler);
    },

    get draftKey() {
      return `${DRAFT_KEY_PREFIX}${this.conversationId}:draft`;
    },

    handleInput(event) {
      if (event.target === this.$refs.prompt) {
        this.saveDraft();
        this.resizeTextarea();
      }
    },

    prepareSubmit() {
      const thinkingSelect = document.querySelector("#thinking-level");
      const thinkingInput = this.$refs.thinkingLevel;
      if (thinkingSelect && thinkingInput) thinkingInput.value = thinkingSelect.value;
      this.saveDraft();
    },

    restoreDraft() {
      const prompt = this.$refs.prompt;
      if (!prompt) return;
      const saved = sessionStorage.getItem(this.draftKey);
      if (!prompt.value && saved) prompt.value = saved;
      if (prompt.value) sessionStorage.setItem(this.draftKey, prompt.value);
    },

    saveDraft() {
      const prompt = this.$refs.prompt;
      if (!prompt) return;
      if (prompt.value) sessionStorage.setItem(this.draftKey, prompt.value);
      else sessionStorage.removeItem(this.draftKey);
    },

    resizeTextarea() {
      const prompt = this.$refs.prompt;
      if (!prompt) return;
      prompt.style.height = "auto";
      const maxHeight = 220;
      prompt.style.height = `${Math.min(prompt.scrollHeight, maxHeight)}px`;
    },

    selectFiles(event) {
      const selected = Array.from(event.target.files || []);
      const accepted = [];
      const rejected = [];

      for (const file of selected) {
        const suffix = `.${file.name.split(".").pop()?.toLowerCase() || ""}`;
        const extensions = SUPPORTED_ATTACHMENTS[file.type] || [];
        if (file.size > MAX_ATTACHMENT_BYTES || !extensions.includes(suffix)) {
          rejected.push(file.name);
        } else {
          accepted.push(file);
        }
      }

      this.clientError = rejected.length
        ? `${rejected.join(", ")} is not a supported file or exceeds the 15 MB limit.`
        : "";
      this.files = accepted.map((file, index) => ({
        file,
        key: `${file.name}-${file.size}-${file.lastModified}-${index}`,
        name: file.name,
      }));
      this.syncFileInput();
    },

    removeFile(key) {
      this.files = this.files.filter((file) => file.key !== key);
      this.syncFileInput();
    },

    syncFileInput() {
      const input = this.$refs.attachments;
      if (!input || typeof DataTransfer === "undefined") return;
      const transfer = new DataTransfer();
      this.files.forEach((item) => transfer.items.add(item.file));
      input.files = transfer.files;
    },

    clearAfterSuccess() {
      if (this.$refs.prompt) this.$refs.prompt.value = "";
      if (this.$refs.attachments) this.$refs.attachments.value = "";
      this.files = [];
      this.clientError = "";
      sessionStorage.removeItem(this.draftKey);
      this.resizeTextarea();
    },
  };
}

function processPanel() {
  return {
    open: false,

    toggle() {
      const scroll = document.querySelector("#message-scroll");
      const previousTop = scroll?.scrollTop || 0;
      this.open = !this.open;
      this.$nextTick(() => {
        if (!scroll) return;
        requestAnimationFrame(() => {
          scroll.scrollTop = previousTop;
          requestAnimationFrame(() => {
            scroll.scrollTop = previousTop;
          });
        });
      });
    },
  };
}

window.Alpine = Alpine;
window.htmx = htmx;
window.themeSwitcher = themeSwitcher;
window.chatShell = chatShell;
window.composerState = composerState;
window.processPanel = processPanel;

document.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-copy-target]");
  if (!button) return;

  const target = document.getElementById(button.dataset.copyTarget);
  const label = button.querySelector("span");
  if (!target || !navigator.clipboard) return;

  try {
    await navigator.clipboard.writeText(target.innerText);
    if (label) label.textContent = "Copied";
    window.setTimeout(() => {
      if (label) label.textContent = "Copy";
    }, 1400);
  } catch {
    if (label) label.textContent = "Copy unavailable";
  }
});

document.addEventListener("keydown", (event) => {
  if (!(event.target instanceof HTMLTextAreaElement)) return;
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    event.preventDefault();
    event.target.form?.requestSubmit();
  }
});

document.addEventListener("htmx:beforeRequest", (event) => {
  const element = event.detail.elt;
  if (!(element instanceof HTMLElement)) return;

  activeHtmxRequest = {
    action: element.dataset.chatAction || "unknown",
    conversationId: element.dataset.conversationId || "",
  };
  element.classList.add("is-submitting");
  element.querySelectorAll("button, select, textarea, input[type=file]").forEach((control) => {
    control.dataset.chatWasEnabled = control.disabled ? "false" : "true";
    control.disabled = true;
  });
  window.dispatchEvent(new CustomEvent("groundedchat-before-request", {
    detail: { element },
  }));
});

document.addEventListener("htmx:afterRequest", (event) => {
  const element = event.detail.elt;
  if (!(element instanceof HTMLElement)) return;

  element.classList.remove("is-submitting");
  element.querySelectorAll("[data-chat-was-enabled]").forEach((control) => {
    control.disabled = control.dataset.chatWasEnabled !== "false" ? false : true;
    delete control.dataset.chatWasEnabled;
  });

  const action = requestAction(element);
  const headerResult = event.detail.xhr?.getResponseHeader("X-GroundedChat-Result");
  const result = headerResult || (event.detail.successful ? "success" : "error");
  const detail = {
    action,
    conversationId: element.dataset.conversationId || activeHtmxRequest?.conversationId || "",
    result,
    successful: event.detail.successful,
  };
  window.dispatchEvent(new CustomEvent("groundedchat-request-result", { detail }));
  if (action === "send" && result === "success") {
    window.dispatchEvent(new CustomEvent("groundedchat-message-complete", {
      detail: { conversationId: element.dataset.conversationId || "" },
    }));
  }
});

document.addEventListener("htmx:afterSettle", (event) => {
  const element = event.detail.elt;
  if (!(element instanceof HTMLElement)) return;
  const action = requestAction(element);
  window.dispatchEvent(new CustomEvent("groundedchat-after-settle", {
    detail: {
      action,
      conversationId: element.dataset.conversationId || activeHtmxRequest?.conversationId || "",
    },
  }));
  activeHtmxRequest = null;
});

Alpine.start();
