import Alpine from "alpinejs";
import htmx from "htmx.org";

const THEME_KEY = "groundedchat-theme";
const KNOWLEDGE_EXPANDED_KEY = "groundedchat:knowledge:expanded";
const SIDEBAR_STATE_KEY = "groundedchat:sidebar:sections:v2";
const PROCESS_STATE_KEY_PREFIX = "groundedchat:conversation:";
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

function settingsStatus(form) {
  return form.querySelector("#settings-save-status");
}

function syncExplorationControl(form) {
  const strategy = form.querySelector("#rag-strategy");
  const checkbox = form.querySelector("#exploration-enabled");
  const hint = form.querySelector("[data-exploration-hint]");
  if (!strategy || !checkbox) return;

  const explorationAvailable = ["balanced", "hybrid"].includes(strategy.value);
  if (!explorationAvailable) {
    checkbox.checked = false;
  }
  checkbox.disabled = !explorationAvailable;
  checkbox.setAttribute("aria-disabled", String(!explorationAvailable));
  if (hint) {
    hint.textContent = explorationAvailable
      ? "Discover topics and suggested questions"
      : "Unavailable in Strict mode";
  }
}

function initializeSettingsForms() {
  document.querySelectorAll('form[data-chat-action="settings"]').forEach((form) => {
    syncExplorationControl(form);
  });
}

function restoreHtmxControls(element) {
  element.querySelectorAll("[data-chat-was-enabled]").forEach((control) => {
    control.disabled = control.dataset.chatWasEnabled !== "false" ? false : true;
    delete control.dataset.chatWasEnabled;
  });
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
    settingsOpen: false,
    isCompact: false,
    settingsTrigger: null,
    notification: { message: "" },
    pendingRequest: null,
    notificationTimer: null,

    init() {
      this.updateCompactMode();
      this.resizeHandler = () => this.updateCompactMode();
      window.addEventListener("resize", this.resizeHandler, { passive: true });
      this.$nextTick(() => {
        this.restoreScrollPosition();
        this.updateScrollState();
      });
    },

    updateCompactMode() {
      this.isCompact = window.matchMedia("(max-width: 1180px)").matches;
      if (!this.isCompact) this.settingsOpen = false;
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
      if (detail.action === "conversation-lifecycle" && detail.result === "success") {
        this.notify("Conversation updated");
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

    toggleSettings() {
      this.settingsTrigger = document.activeElement;
      this.settingsOpen = !this.settingsOpen;
      this.$nextTick(() => {
        if (this.settingsOpen) {
          document.getElementById("settings-model")?.focus({ preventScroll: true });
        } else {
          this.settingsTrigger?.focus?.({ preventScroll: true });
        }
      });
    },

    closeSettings() {
      if (!this.settingsOpen) return;
      this.settingsOpen = false;
      this.$nextTick(() => this.settingsTrigger?.focus?.({ preventScroll: true }));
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
    uploadMenuOpen: false,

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
      this.uploadMenuOpen = false;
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

function knowledgeAccordion() {
  return {
    restoring: false,

    init() {
      this.restore();
    },

    get stored() {
      try {
        return JSON.parse(sessionStorage.getItem(KNOWLEDGE_EXPANDED_KEY) || "{}");
      } catch {
        return {};
      }
    },

    set stored(value) {
      sessionStorage.setItem(KNOWLEDGE_EXPANDED_KEY, JSON.stringify(value));
    },

    restore() {
      this.restoring = true;
      const expanded = this.stored;
      this.$root.querySelectorAll("details[data-knowledge-id]").forEach((item) => {
        item.open = expanded[String(item.dataset.knowledgeId)] === true;
      });
      this.$nextTick(() => {
        this.restoring = false;
      });
    },

    persist(event) {
      if (this.restoring || !event.target.matches("details[data-knowledge-id]")) return;
      const expanded = this.stored;
      expanded[event.target.dataset.knowledgeId] = event.target.open;
      this.stored = expanded;
    },
  };
}

function graphLabState() {
  return {
    scale: 1,
    offsetX: 0,
    offsetY: 0,
    panStart: null,
    init() {
      this.render();
      this.refreshHandler = () => window.setTimeout(() => this.render(), 0);
      window.addEventListener("groundedchat-after-settle", this.refreshHandler);
    },
    resetView() {
      this.scale = 1;
      this.offsetX = 0;
      this.offsetY = 0;
      this.render();
    },
    render() {
      const canvas = this.$root.querySelector(".graph-canvas");
      const payloadNode = this.$root.querySelector("#graph-lab-payload");
      const svg = canvas?.querySelector(".graph-svg");
      if (!canvas || !payloadNode || !svg) return;
      let payload;
      try {
        payload = JSON.parse(payloadNode.textContent || "{}");
      } catch {
        return;
      }
      const nodes = payload.nodes || [];
      const edges = payload.edges || [];
      const positions = new Map();
      nodes.forEach((node, index) => {
        const angle = (Math.PI * 2 * index) / Math.max(nodes.length, 1);
        positions.set(node.id, {
          x: 350 + Math.cos(angle) * Math.min(250, 55 + nodes.length * 16),
          y: 175 + Math.sin(angle) * Math.min(120, 36 + nodes.length * 9),
        });
      });
      while (svg.firstChild) svg.removeChild(svg.firstChild);
      svg.setAttribute("viewBox", "0 0 700 350");
      svg.classList.remove("is-panning");
      const stage = document.createElementNS("http://www.w3.org/2000/svg", "g");
      stage.setAttribute(
        "transform",
        `translate(${this.offsetX} ${this.offsetY}) scale(${this.scale})`,
      );
      const lineGroup = document.createElementNS("http://www.w3.org/2000/svg", "g");
      const nodeGroup = document.createElementNS("http://www.w3.org/2000/svg", "g");
      edges.forEach((edge) => {
        const start = positions.get(edge.source);
        const end = positions.get(edge.target);
        if (!start || !end) return;
        const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
        line.setAttribute("x1", start.x); line.setAttribute("y1", start.y);
        line.setAttribute("x2", end.x); line.setAttribute("y2", end.y);
        line.classList.add("graph-edge", edge.seed ? "is-seed" : "");
        line.addEventListener("click", () => this.showInspector(`<strong>${edge.relation}</strong><small>${edge.document} · ${edge.chunk_id}</small><p>${edge.excerpt}</p>`));
        lineGroup.appendChild(line);
      });
      nodes.forEach((node) => {
        const point = positions.get(node.id);
        const group = document.createElementNS("http://www.w3.org/2000/svg", "g");
        group.classList.add("graph-node", node.seed ? "is-seed" : "");
        const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
        circle.setAttribute("cx", point.x); circle.setAttribute("cy", point.y); circle.setAttribute("r", node.seed ? "18" : "14");
        const label = document.createElementNS("http://www.w3.org/2000/svg", "text");
        label.setAttribute("x", point.x); label.setAttribute("y", point.y + 30); label.setAttribute("text-anchor", "middle");
        label.textContent = node.label.length > 22 ? `${node.label.slice(0, 21)}…` : node.label;
        group.append(circle, label);
        group.addEventListener("click", () => this.showInspector(`<strong>${node.label}</strong><small>${node.type} · ${node.seed ? "seed" : "expanded"}</small><p>${Object.entries(node.properties || {}).map(([key, value]) => `${key}: ${value}`).join(" · ") || "Evidence-backed graph node."}</p>`));
        nodeGroup.appendChild(group);
      });
      stage.append(lineGroup, nodeGroup);
      svg.append(stage);
      svg.onpointerdown = (event) => {
        if (event.button !== 0) return;
        this.panStart = {
          x: event.clientX,
          y: event.clientY,
          offsetX: this.offsetX,
          offsetY: this.offsetY,
        };
        svg.setPointerCapture?.(event.pointerId);
        svg.classList.add("is-panning");
      };
      svg.onpointermove = (event) => {
        if (!this.panStart) return;
        this.offsetX = this.panStart.offsetX + (event.clientX - this.panStart.x) / 1.5;
        this.offsetY = this.panStart.offsetY + (event.clientY - this.panStart.y) / 1.5;
        stage.setAttribute(
          "transform",
          `translate(${this.offsetX} ${this.offsetY}) scale(${this.scale})`,
        );
      };
      svg.onpointerup = (event) => {
        this.panStart = null;
        svg.releasePointerCapture?.(event.pointerId);
        svg.classList.remove("is-panning");
      };
      svg.onpointercancel = () => {
        this.panStart = null;
        svg.classList.remove("is-panning");
      };
      svg.onwheel = (event) => {
        event.preventDefault();
        this.scale = Math.min(
          2.4,
          Math.max(0.65, this.scale * (event.deltaY < 0 ? 1.1 : 0.9)),
        );
        stage.setAttribute(
          "transform",
          `translate(${this.offsetX} ${this.offsetY}) scale(${this.scale})`,
        );
      };
      const resetButton = canvas.querySelector("[data-graph-reset]");
      if (resetButton) resetButton.onclick = () => this.resetView();
    },
    showInspector(markup) {
      const inspector = this.$root.querySelector("[data-graph-inspector]");
      if (inspector) inspector.innerHTML = `<span class="eyebrow">Inspector</span>${markup}`;
    },
  };
}

function readSessionObject(key) {
  try {
    return JSON.parse(sessionStorage.getItem(key) || "{}");
  } catch {
    return {};
  }
}

function writeSessionObject(key, value) {
  sessionStorage.setItem(key, JSON.stringify(value));
}

function conversationProcessKey() {
  const conversationId = document.querySelector("#message-scroll")?.dataset.conversationId;
  return `${PROCESS_STATE_KEY_PREFIX}${conversationId || "unknown"}:process-open`;
}

function restoreProcessState() {
  const openMessages = readSessionObject(conversationProcessKey());
  document.querySelectorAll("details[data-process-message-id]").forEach((details) => {
    details.open = openMessages[String(details.dataset.processMessageId)] === true;
  });
}

function restoreSidebarState() {
  const stored = readSessionObject(SIDEBAR_STATE_KEY);
  document.querySelectorAll("details[data-sidebar-section]").forEach((details) => {
    const section = details.dataset.sidebarSection;
    if (Object.prototype.hasOwnProperty.call(stored, section)) details.open = stored[section] === true;
  });
}

function persistDisclosureState(event) {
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

window.Alpine = Alpine;
window.htmx = htmx;
window.themeSwitcher = themeSwitcher;
window.chatShell = chatShell;
window.composerState = composerState;
window.knowledgeAccordion = knowledgeAccordion;
window.graphLabState = graphLabState;

document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-explore-question]");
  if (!button) return;
  const prompt = document.getElementById("prompt");
  if (!prompt) return;
  if (prompt.value.trim()) {
    window.dispatchEvent(
      new CustomEvent("groundedchat:notify", {
        detail: { message: "Composer already contains a draft." },
      }),
    );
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

document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-audio-target]");
  if (!button) return;
  const audio = document.getElementById(button.dataset.audioTarget);
  if (!audio) return;
  audio.currentTime = Number(button.dataset.audioStart || 0);
  audio.play().catch(() => {});
});

document.addEventListener("keydown", (event) => {
  if (!(event.target instanceof HTMLTextAreaElement)) return;
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    event.preventDefault();
    event.target.form?.requestSubmit();
  }
});

document.addEventListener("change", (event) => {
  const form = event.target.closest?.('form[data-chat-action="settings"]');
  if (form) {
    syncExplorationControl(form);
  }
});

document.addEventListener("focusout", (event) => {
  const form = event.target.closest?.('form[data-chat-action="settings"]');
  if (form) {
    syncExplorationControl(form);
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
  if (element.dataset.chatAction === "settings") {
    element.setAttribute("aria-busy", "true");
    const status = settingsStatus(element);
    if (status) status.textContent = "Saving…";
  } else {
    element.querySelectorAll("button, select, textarea, input[type=file]").forEach((control) => {
      control.dataset.chatWasEnabled = control.disabled ? "false" : "true";
      control.disabled = true;
    });
  }
  window.dispatchEvent(new CustomEvent("groundedchat-before-request", {
    detail: { element },
  }));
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
    if (result === "success") {
      const status = settingsStatus(element);
      if (status) status.textContent = "Saved";
    } else {
      const status = settingsStatus(element);
      if (status) status.textContent = "Unable to save";
    }
  } else {
    restoreHtmxControls(element);
  }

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
  initializeSettingsForms();
  restoreSidebarState();
  restoreProcessState();
  window.dispatchEvent(new CustomEvent("groundedchat-after-settle", {
    detail: {
      action,
      conversationId: element.dataset.conversationId || activeHtmxRequest?.conversationId || "",
    },
  }));
  activeHtmxRequest = null;
});

document.addEventListener("toggle", persistDisclosureState, true);

window.addEventListener("groundedchat:conversation-renamed", (event) => {
  const detail = event.detail || {};
  const appShell = document.getElementById("app-shell");
  const activeConversationId = appShell?.dataset?.conversationId || "";
  const header = document.getElementById("conversation-header-title");
  if (header && String(detail.conversationId) === activeConversationId) {
    header.textContent = detail.title;
  }
  if (String(detail.conversationId) === activeConversationId) {
    document.title = `${detail.title} · GroundedChat`;
  }
});

window.addEventListener("groundedchat:conversation-created", (event) => {
  const detail = event.detail || {};
  const appShell = document.getElementById("app-shell");
  if (!appShell || !detail.conversationId) return;
  appShell.dataset.conversationId = String(detail.conversationId);
  const shell = window.Alpine?.$data?.(appShell);
  if (shell) shell.conversationId = String(detail.conversationId);
});

restoreSidebarState();
restoreProcessState();
initializeSettingsForms();
Alpine.start();
