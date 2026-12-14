/**
 * Application controller: coordinates state, sidebar history, and streaming chat.
 */
(function () {
  const { ChatAPI, ChatUI } = window;

  const state = {
    conversations: [],
    activeConversationId: null,
    isStreaming: false,
    abortController: null,
    lastFailedMessage: null,
  };

  async function refreshHealth() {
    try {
      const health = await ChatAPI.fetchHealth();
      ChatUI.setStatus(health);
    } catch {
      ChatUI.setStatus(null);
    }
  }

  async function loadConversations(selectId = null) {
    try {
      const data = await ChatAPI.fetchConversations();
      state.conversations = data.conversations || [];
      if (selectId) {
        state.activeConversationId = selectId;
      }
      renderSidebar();
    } catch (err) {
      ChatUI.showError(`Could not load chat history: ${err.message}`);
    }
  }

  function renderSidebar() {
    ChatUI.renderConversationList(
      state.conversations,
      state.activeConversationId,
      selectConversation,
      handleDeleteConversation
    );
  }

  async function selectConversation(conversationId) {
    if (state.isStreaming) return;
    ChatUI.hideError();
    state.lastFailedMessage = null;

    try {
      const data = await ChatAPI.fetchConversation(conversationId);
      state.activeConversationId = conversationId;
      renderSidebar();
      ChatUI.closeMobileSidebar();

      const messages = data.messages || [];
      if (messages.length === 0) {
        ChatUI.clearMessagesView();
      } else {
        ChatUI.el.messagesContainer.innerHTML = "";
        for (const msg of messages) {
          ChatUI.appendMessage(msg);
        }
        ChatUI.scrollToBottom(true);
      }
    } catch (err) {
      ChatUI.showError(`Failed to open conversation: ${err.message}`);
    }
  }

  function startNewChat() {
    if (state.isStreaming) {
      stopStreaming();
    }
    ChatUI.hideError();
    state.activeConversationId = null;
    state.lastFailedMessage = null;
    ChatUI.clearMessagesView();
    renderSidebar();
    ChatUI.closeMobileSidebar();
    ChatUI.el.messageInput.focus();
  }

  async function handleClearCurrentChat() {
    if (state.isStreaming || !state.activeConversationId) return;

    try {
      await ChatAPI.clearConversation(state.activeConversationId);
      ChatUI.clearMessagesView();
      ChatUI.hideError();
      await loadConversations(state.activeConversationId);
      ChatUI.el.messageInput.focus();
    } catch (err) {
      ChatUI.showError(`Failed to clear chat: ${err.message}`);
    }
  }

  async function handleDeleteConversation(conversationId) {
    if (state.isStreaming) return;
    try {
      await ChatAPI.deleteConversation(conversationId);
      if (state.activeConversationId === conversationId) {
        state.activeConversationId = null;
        ChatUI.clearMessagesView();
      }
      await loadConversations();
    } catch (err) {
      ChatUI.showError(`Failed to delete conversation: ${err.message}`);
    }
  }

  async function handleClearAllHistory() {
    if (state.isStreaming || state.conversations.length === 0) return;
    const confirmed = window.confirm("Delete all saved conversations? This cannot be undone.");
    if (!confirmed) return;

    try {
      await ChatAPI.deleteAllConversations();
      state.activeConversationId = null;
      state.conversations = [];
      ChatUI.clearMessagesView();
      renderSidebar();
      ChatUI.closeMobileSidebar();
    } catch (err) {
      ChatUI.showError(`Failed to clear history: ${err.message}`);
    }
  }

  function stopStreaming() {
    if (state.abortController) {
      state.abortController.abort();
      state.abortController = null;
    }
  }

  async function sendMessage(rawText, isRetry = false) {
    const text = (rawText || "").trim();
    if (!text || state.isStreaming) return;

    ChatUI.hideError();
    state.lastFailedMessage = null;
    state.isStreaming = true;
    state.abortController = new AbortController();

    if (!isRetry) {
      ChatUI.el.messageInput.value = "";
      ChatUI.autoResizeInput();
    }
    ChatUI.updateComposerState(true);

    // Render user bubble immediately (unless retrying after an error when user bubble is already shown)
    if (!isRetry) {
      ChatUI.appendMessage({
        role: "user",
        content: text,
        created_at: new Date().toISOString(),
      });
    }

    const assistantHandle = ChatUI.appendMessage({
      role: "assistant",
      content: "",
      isStreaming: true,
    });
    ChatUI.scrollToBottom(true);

    let accumulated = "";
    let finalized = false;

    try {
      await ChatAPI.streamChat({
        conversationId: state.activeConversationId,
        message: text,
        retry: isRetry,
        signal: state.abortController.signal,
        onStart(event) {
          if (event.conversation && event.conversation.id) {
            state.activeConversationId = event.conversation.id;
            loadConversations(event.conversation.id);
          }
        },
        onDelta(chunk) {
          accumulated += chunk;
          assistantHandle.setContent(accumulated, true);
          ChatUI.scrollToBottom(false);
        },
        onDone(event) {
          finalized = true;
          const finalContent = (event && event.assistant_message && event.assistant_message.content) || accumulated;
          const timestamp = (event && event.assistant_message && event.assistant_message.created_at) || new Date().toISOString();
          if (finalContent.trim()) {
            assistantHandle.finalize(finalContent, timestamp);
          } else {
            assistantHandle.row.remove();
          }
          if (event && event.conversation) {
            state.activeConversationId = event.conversation.id;
            loadConversations(event.conversation.id);
          }
          ChatUI.scrollToBottom(false);
        },
        onError(err) {
          finalized = true;
          assistantHandle.row.remove();
          state.lastFailedMessage = text;
          ChatUI.showError(err.message, true);
        },
      });
    } catch (err) {
      if (err.name === "AbortError") {
        if (accumulated.trim()) {
          assistantHandle.finalize(accumulated, new Date().toISOString());
        } else {
          assistantHandle.row.remove();
        }
        loadConversations(state.activeConversationId);
      } else if (!finalized) {
        assistantHandle.row.remove();
        state.lastFailedMessage = text;
        ChatUI.showError(err.message || "Network error. Please try again.", true);
      }
    } finally {
      state.isStreaming = false;
      state.abortController = null;
      ChatUI.updateComposerState(false);
      ChatUI.el.messageInput.focus();
    }
  }

  function bindEvents() {
    document.getElementById("themeToggleBtn").addEventListener("click", ChatUI.toggleTheme);
    document.getElementById("openSidebarBtn").addEventListener("click", () => ChatUI.toggleSidebar());
    document.getElementById("closeSidebarBtn").addEventListener("click", () => ChatUI.toggleSidebar(false));
    document.getElementById("sidebarBackdrop").addEventListener("click", () => ChatUI.toggleSidebar(false));
    document.getElementById("newChatBtn").addEventListener("click", startNewChat);
    document.getElementById("clearChatBtn").addEventListener("click", handleClearCurrentChat);
    document.getElementById("clearAllHistoryBtn").addEventListener("click", handleClearAllHistory);
    document.getElementById("dismissBannerBtn").addEventListener("click", ChatUI.dismissModeBanner);
    document.getElementById("dismissErrorBtn").addEventListener("click", ChatUI.hideError);
    document.getElementById("scrollBottomBtn").addEventListener("click", () => ChatUI.scrollToBottom(true));
    document.getElementById("stopBtn").addEventListener("click", stopStreaming);

    document.getElementById("retryBtn").addEventListener("click", () => {
      if (state.lastFailedMessage) {
        sendMessage(state.lastFailedMessage, true);
      }
    });

    document.getElementById("chatForm").addEventListener("submit", (e) => {
      e.preventDefault();
      sendMessage(ChatUI.el.messageInput.value);
    });

    ChatUI.el.messageInput.addEventListener("input", () => {
      ChatUI.autoResizeInput();
      ChatUI.updateComposerState(state.isStreaming);
    });

    ChatUI.el.messageInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        if (!state.isStreaming && ChatUI.el.messageInput.value.trim()) {
          sendMessage(ChatUI.el.messageInput.value);
        }
      }
    });

    document.querySelectorAll(".starter-card").forEach((card) => {
      card.addEventListener("click", () => {
        const prompt = card.getAttribute("data-prompt");
        if (prompt) {
          sendMessage(prompt);
        }
      });
    });
  }

  async function init() {
    ChatUI.initTheme();
    ChatUI.updateComposerState(false);
    bindEvents();
    await Promise.all([refreshHealth(), loadConversations()]);
    ChatUI.el.messageInput.focus();
  }

  init();
})();
