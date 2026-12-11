import {
  DRAFT_KEY_PREFIX,
  KNOWLEDGE_EXPANDED_KEY,
  PROCESS_STATE_KEY_PREFIX,
  SCROLL_KEY_SUFFIX,
  SCROLL_THRESHOLD,
  SUPPORTED_ATTACHMENTS,
  MAX_ATTACHMENT_BYTES,
  THEME_KEY,
} from "./constants.js";

export function themeSwitcher() {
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
      if (meta) meta.content = this.theme === "light" ? "#f3f0e8" : "#141413";
    },
  };
}

export function chatShell(config = {}) {
  return {
    conversationId: String(config.conversationId || ""),
    showJumpToLatest: false,
    hasNewResponse: false,
    settingsOpen: false,
    sidebarOpen: false,
    isCompact: false,
    isPhone: false,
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
      this.isPhone = window.matchMedia("(max-width: 760px)").matches;
      if (!this.isCompact) this.settingsOpen = false;
      if (!this.isPhone) this.sidebarOpen = false;
    },

    toggleSidebar() {
      this.sidebarOpen = !this.sidebarOpen;
      if (this.sidebarOpen) this.$nextTick(() => document.querySelector("#conversation-sidebar-region .new-chat-form button")?.focus({ preventScroll: true }));
    },

    closeDrawers() {
      this.sidebarOpen = false;
      this.closeSettings();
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
      const scroll = this.scrollElement;
      this.pendingRequest = {
        action: element?.dataset?.chatAction || "unknown",
        conversationId: element?.dataset?.conversationId || this.conversationId,
        wasNearBottom: this.isNearBottom(),
        scrollTop: scroll?.scrollTop || 0,
        focusId: document.activeElement?.id || "",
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
        if (request.result === "success" && ["send", "retry"].includes(action)) {
          if (request.wasNearBottom) this.scrollToLatest({ behavior: "auto" });
          else {
            this.hasNewResponse = true;
            this.updateScrollState();
          }
          this.focusComposer(request.focusId);
        } else if (action === "settings" || request.result === "error") {
          this.restoreScroll(request.scrollTop);
          this.restoreFocus(request.focusId);
        } else if (action === "conversation") {
          this.sidebarOpen = false;
          this.conversationId = String(request.conversationId || this.conversationId);
          this.restoreScrollPosition();
          this.updateScrollState();
        }
        this.pendingRequest = null;
      });
    },

    focusComposer(originalFocusId) {
      if (originalFocusId && !["prompt", "send-button"].includes(originalFocusId)) return;
      document.getElementById("prompt")?.focus({ preventScroll: true });
    },

    toggleSettings() {
      this.settingsTrigger = document.activeElement;
      this.settingsOpen = !this.settingsOpen;
      this.$nextTick(() => {
        if (this.settingsOpen) document.getElementById("settings-model")?.focus({ preventScroll: true });
        else this.settingsTrigger?.focus?.({ preventScroll: true });
      });
    },

    closeSettings() {
      if (!this.settingsOpen) return;
      this.settingsOpen = false;
      this.$nextTick(() => this.settingsTrigger?.focus?.({ preventScroll: true }));
    },

    restoreFocus(focusId) {
      if (focusId) document.getElementById(focusId)?.focus({ preventScroll: true });
    },

    scrollToLatest({ behavior = "smooth" } = {}) {
      const scroll = this.scrollElement;
      if (!scroll) return;
      const nextBehavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : behavior;
      scroll.scrollTo({ top: scroll.scrollHeight, behavior: nextBehavior });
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
      if (this.scrollElement && this.conversationId) {
        sessionStorage.setItem(this.scrollKey(), String(this.scrollElement.scrollTop));
      }
    },

    restoreScrollPosition() {
      const value = sessionStorage.getItem(this.scrollKey());
      // A conversation opened for the first time starts at its latest message.
      if (value === null) this.scrollToLatest({ behavior: "auto" });
      else this.restoreScroll(Number(value));
    },

    notify(message) {
      this.notification.message = message;
      window.clearTimeout(this.notificationTimer);
      this.notificationTimer = window.setTimeout(() => { this.notification.message = ""; }, 2600);
    },
  };
}

export function composerState(config = {}) {
  return {
    conversationId: String(config.conversationId || ""),
    files: [],
    clientError: "",
    uploadMenuOpen: false,
    elapsed: 0,
    elapsedTimer: null,

    startTimer() {
      this.stopTimer();
      const started = Date.now();
      this.elapsedTimer = window.setInterval(() => {
        this.elapsed = Math.floor((Date.now() - started) / 1000);
      }, 1000);
    },

    stopTimer() {
      window.clearInterval(this.elapsedTimer);
      this.elapsedTimer = null;
      this.elapsed = 0;
    },

    init() {
      this.restoreDraft();
      this.resizeTextarea();
      this.messageCompleteHandler = (event) => {
        if (String(event.detail?.conversationId) === this.conversationId) this.clearAfterSuccess();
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
      prompt.style.height = `${Math.min(prompt.scrollHeight, 220)}px`;
    },

    selectFiles(event) {
      this.uploadMenuOpen = false;
      const accepted = [];
      const rejected = [];
      for (const file of Array.from(event.target.files || [])) {
        const suffix = `.${file.name.split(".").pop()?.toLowerCase() || ""}`;
        const extensions = SUPPORTED_ATTACHMENTS[file.type] || [];
        if (file.size > MAX_ATTACHMENT_BYTES || !extensions.includes(suffix)) rejected.push(file.name);
        else accepted.push(file);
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

export function knowledgeAccordion() {
  return {
    restoring: false,
    init() { this.restore(); },
    get stored() {
      try { return JSON.parse(sessionStorage.getItem(KNOWLEDGE_EXPANDED_KEY) || "{}"); }
      catch { return {}; }
    },
    set stored(value) { sessionStorage.setItem(KNOWLEDGE_EXPANDED_KEY, JSON.stringify(value)); },
    restore() {
      this.restoring = true;
      const expanded = this.stored;
      this.$root.querySelectorAll("details[data-knowledge-id]").forEach((item) => {
        item.open = expanded[String(item.dataset.knowledgeId)] === true;
      });
      this.$nextTick(() => { this.restoring = false; });
    },
    persist(event) {
      if (this.restoring || !event.target.matches("details[data-knowledge-id]")) return;
      const expanded = this.stored;
      expanded[event.target.dataset.knowledgeId] = event.target.open;
      this.stored = expanded;
    },
  };
}
