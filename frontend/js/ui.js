/**
 * DOM rendering, theme management, copy actions, and scroll helpers.
 */
window.ChatUI = (function () {
  const THEME_KEY = "mini-ai-chatbot-theme";

  const el = {
    sidebar: document.getElementById("sidebar"),
    sidebarBackdrop: document.getElementById("sidebarBackdrop"),
    conversationList: document.getElementById("conversationList"),
    chatViewport: document.getElementById("chatViewport"),
    welcomeScreen: document.getElementById("welcomeScreen"),
    messagesContainer: document.getElementById("messagesContainer"),
    scrollBottomBtn: document.getElementById("scrollBottomBtn"),
    messageInput: document.getElementById("messageInput"),
    sendBtn: document.getElementById("sendBtn"),
    sendIcon: document.getElementById("sendIcon"),
    sendSpinner: document.getElementById("sendSpinner"),
    stopBtn: document.getElementById("stopBtn"),
    clearChatBtn: document.getElementById("clearChatBtn"),
    statusBadge: document.getElementById("statusBadge"),
    modeBanner: document.getElementById("modeBanner"),
    modeBannerText: document.getElementById("modeBannerText"),
    errorBanner: document.getElementById("errorBanner"),
    errorMessageText: document.getElementById("errorMessageText"),
    retryBtn: document.getElementById("retryBtn"),
    sunIcon: document.getElementById("sunIcon"),
    moonIcon: document.getElementById("moonIcon"),
  };

  function formatTime(isoString) {
    const date = isoString ? new Date(isoString) : new Date();
    if (Number.isNaN(date.getTime())) return "";
    return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }

  function formatFullDate(isoString) {
    const date = isoString ? new Date(isoString) : new Date();
    if (Number.isNaN(date.getTime())) return "";
    return date.toLocaleString();
  }

  function initTheme() {
    const saved = localStorage.getItem(THEME_KEY);
    const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    applyTheme(saved || (prefersDark ? "dark" : "light"));
  }

  function applyTheme(theme) {
    const resolved = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", resolved);
    localStorage.setItem(THEME_KEY, resolved);

    if (resolved === "dark") {
      el.sunIcon.classList.remove("hidden");
      el.moonIcon.classList.add("hidden");
    } else {
      el.sunIcon.classList.add("hidden");
      el.moonIcon.classList.remove("hidden");
    }
  }

  function toggleTheme() {
    const current = document.documentElement.getAttribute("data-theme") || "dark";
    applyTheme(current === "dark" ? "light" : "dark");
  }

  function isMobileViewport() {
    return window.innerWidth <= 820;
  }

  function toggleSidebar(forceOpen) {
    if (isMobileViewport()) {
      const shouldOpen = typeof forceOpen === "boolean" ? forceOpen : !el.sidebar.classList.contains("open");
      el.sidebar.classList.toggle("open", shouldOpen);
      el.sidebarBackdrop.classList.toggle("visible", shouldOpen);
    } else {
      const shouldCollapse = typeof forceOpen === "boolean" ? !forceOpen : !el.sidebar.classList.contains("collapsed");
      el.sidebar.classList.toggle("collapsed", shouldCollapse);
    }
  }

  function closeMobileSidebar() {
    if (isMobileViewport()) {
      el.sidebar.classList.remove("open");
      el.sidebarBackdrop.classList.remove("visible");
    }
  }

  function setStatus(health) {
    if (!health) {
      el.statusBadge.textContent = "Offline";
      el.statusBadge.className = "status-badge offline";
      return;
    }

    if (health.demo_mode) {
      el.statusBadge.textContent = "Demo Mode";
      el.statusBadge.className = "status-badge demo";
      el.statusBadge.title = "Running built-in Demo Mode (no API key configured)";
      el.modeBannerText.textContent =
        "Running in Demo Mode. Add GEMINI_API_KEY (or OPENAI_API_KEY) to your .env file and restart for live AI responses.";
      el.modeBanner.classList.remove("hidden");
    } else {
      el.statusBadge.textContent = `${health.provider.toUpperCase()} · ${health.model}`;
      el.statusBadge.className = "status-badge live";
      el.statusBadge.title = `Connected to ${health.provider} (${health.model})`;
      el.modeBanner.classList.add("hidden");
    }
  }

  function dismissModeBanner() {
    el.modeBanner.classList.add("hidden");
  }

  function showError(message, showRetry = false) {
    el.errorMessageText.textContent = message || "Something went wrong.";
    el.retryBtn.classList.toggle("hidden", !showRetry);
    el.errorBanner.classList.remove("hidden");
  }

  function hideError() {
    el.errorBanner.classList.add("hidden");
    el.retryBtn.classList.add("hidden");
  }

  function autoResizeInput() {
    el.messageInput.style.height = "auto";
    el.messageInput.style.height = `${Math.min(el.messageInput.scrollHeight, 180)}px`;
  }

  function updateComposerState(isStreaming) {
    const hasText = el.messageInput.value.trim().length > 0;
    el.sendBtn.disabled = isStreaming || !hasText;
    el.messageInput.disabled = isStreaming;
    el.sendIcon.classList.toggle("hidden", isStreaming);
    el.sendSpinner.classList.toggle("hidden", !isStreaming);
    el.stopBtn.classList.toggle("hidden", !isStreaming);
  }

  function renderConversationList(conversations, activeId, onSelect, onDelete) {
    el.conversationList.innerHTML = "";

    if (!conversations || conversations.length === 0) {
      const empty = document.createElement("div");
      empty.className = "conversation-empty";
      empty.textContent = "No conversations yet. Start chatting below!";
      el.conversationList.appendChild(empty);
      return;
    }

    for (const conv of conversations) {
      const item = document.createElement("div");
      item.className = `conv-item${conv.id === activeId ? " active" : ""}`;
      item.setAttribute("role", "button");
      item.tabIndex = 0;
      item.title = conv.title;

      const titleSpan = document.createElement("span");
      titleSpan.className = "conv-title";
      titleSpan.textContent = conv.title || "New Chat";

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "conv-delete-btn";
      delBtn.title = "Delete conversation";
      delBtn.setAttribute("aria-label", `Delete ${conv.title}`);
      delBtn.innerHTML =
        '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6L6 18M6 6l12 12"/></svg>';

      delBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        onDelete(conv.id);
      });

      item.addEventListener("click", () => onSelect(conv.id));
      item.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onSelect(conv.id);
        }
      });

      item.appendChild(titleSpan);
      item.appendChild(delBtn);
      el.conversationList.appendChild(item);
    }
  }

  function showWelcome() {
    el.welcomeScreen.classList.remove("hidden");
    el.messagesContainer.classList.add("hidden");
    el.messagesContainer.innerHTML = "";
    el.clearChatBtn.disabled = true;
    updateScrollBottomButton();
  }

  function showMessages() {
    el.welcomeScreen.classList.add("hidden");
    el.messagesContainer.classList.remove("hidden");
    el.clearChatBtn.disabled = false;
  }

  function clearMessagesView() {
    el.messagesContainer.innerHTML = "";
    showWelcome();
  }

  async function copyToClipboard(text, buttonEl, defaultLabel) {
    try {
      await navigator.clipboard.writeText(text);
      buttonEl.classList.add("copied");
      const labelTarget = buttonEl.querySelector("span") || buttonEl;
      labelTarget.textContent = "Copied!";
      setTimeout(() => {
        buttonEl.classList.remove("copied");
        labelTarget.textContent = defaultLabel;
      }, 1600);
    } catch {
      showError("Unable to access clipboard in this browser.");
    }
  }

  function createCopyButton(getTextFn) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "msg-copy-btn";
    btn.title = "Copy response";
    btn.innerHTML =
      '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<rect x="9" y="9" width="13" height="13" rx="2" ry="2"/>' +
      '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>' +
      "</svg><span>Copy</span>";

    btn.addEventListener("click", () => copyToClipboard(getTextFn(), btn, "Copy"));
    return btn;
  }

  function appendMessage({ role, content, created_at, isStreaming = false }) {
    showMessages();

    const row = document.createElement("div");
    row.className = `message-row ${role}`;

    if (role === "assistant") {
      const avatar = document.createElement("div");
      avatar.className = "avatar assistant";
      avatar.setAttribute("aria-hidden", "true");
      avatar.textContent = "✦";
      row.appendChild(avatar);
    }

    const wrap = document.createElement("div");
    wrap.className = "message-bubble-wrap";

    const bubble = document.createElement("div");
    bubble.className = "message-bubble";

    let rawText = content || "";

    if (role === "user") {
      bubble.textContent = rawText;
    } else if (isStreaming && !rawText) {
      bubble.innerHTML =
        '<div class="typing-indicator" aria-label="AI is typing">' +
        '<span class="typing-dot"></span><span class="typing-dot"></span><span class="typing-dot"></span>' +
        "</div>";
    } else {
      bubble.innerHTML = window.MarkdownRenderer.render(rawText);
    }

    const meta = document.createElement("div");
    meta.className = "message-meta";

    const timeEl = document.createElement("time");
    timeEl.textContent = isStreaming ? "Typing…" : formatTime(created_at);
    if (created_at) timeEl.title = formatFullDate(created_at);
    meta.appendChild(timeEl);

    let copyBtn = null;
    if (role === "assistant") {
      copyBtn = createCopyButton(() => rawText);
      if (isStreaming) copyBtn.classList.add("hidden");
      meta.appendChild(copyBtn);
    }

    wrap.appendChild(bubble);
    wrap.appendChild(meta);
    row.appendChild(wrap);
    el.messagesContainer.appendChild(row);

    return {
      row,
      bubble,
      timeEl,
      copyBtn,
      setContent(newText, stillStreaming) {
        rawText = newText;
        if (stillStreaming && !newText) {
          bubble.innerHTML =
            '<div class="typing-indicator" aria-label="AI is typing">' +
            '<span class="typing-dot"></span><span class="typing-dot"></span><span class="typing-dot"></span>' +
            "</div>";
          return;
        }
        bubble.innerHTML = window.MarkdownRenderer.render(newText);
        if (stillStreaming) {
          const cursor = document.createElement("span");
          cursor.className = "streaming-cursor";
          const lastTarget = bubble.lastElementChild || bubble;
          lastTarget.appendChild(cursor);
        }
      },
      finalize(finalText, timestamp) {
        rawText = finalText;
        bubble.innerHTML = window.MarkdownRenderer.render(finalText);
        timeEl.textContent = formatTime(timestamp);
        if (timestamp) timeEl.title = formatFullDate(timestamp);
        if (copyBtn && finalText.trim()) {
          copyBtn.classList.remove("hidden");
        }
      },
    };
  }

  function isNearBottom() {
    const { scrollTop, scrollHeight, clientHeight } = el.chatViewport;
    return scrollHeight - scrollTop - clientHeight < 120;
  }

  function scrollToBottom(force = false) {
    if (force || isNearBottom()) {
      el.chatViewport.scrollTop = el.chatViewport.scrollHeight;
    }
    updateScrollBottomButton();
  }

  function updateScrollBottomButton() {
    const hiddenMessages = el.messagesContainer.classList.contains("hidden");
    if (hiddenMessages || isNearBottom()) {
      el.scrollBottomBtn.classList.add("hidden");
    } else {
      el.scrollBottomBtn.classList.remove("hidden");
    }
  }

  // Delegated copy handler for fenced code blocks inside assistant bubbles
  el.messagesContainer.addEventListener("click", (e) => {
    const btn = e.target.closest('[data-action="copy-code"]');
    if (!btn) return;
    const codeBlock = btn.closest(".code-block");
    const codeEl = codeBlock ? codeBlock.querySelector("pre code") : null;
    if (codeEl) {
      copyToClipboard(codeEl.textContent || "", btn, "Copy");
    }
  });

  el.chatViewport.addEventListener("scroll", updateScrollBottomButton);

  return {
    el,
    initTheme,
    toggleTheme,
    toggleSidebar,
    closeMobileSidebar,
    setStatus,
    dismissModeBanner,
    showError,
    hideError,
    autoResizeInput,
    updateComposerState,
    renderConversationList,
    showWelcome,
    clearMessagesView,
    appendMessage,
    scrollToBottom,
  };
})();
