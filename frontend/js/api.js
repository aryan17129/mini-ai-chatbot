/**
 * Backend REST & Server-Sent Events (SSE) API client.
 */
window.ChatAPI = (function () {
  async function requestJson(url, options = {}) {
    const response = await fetch(url, {
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
      ...options,
    });

    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = data.detail || data.error || `Request failed (${response.status})`;
      throw new Error(detail);
    }
    return data;
  }

  function fetchHealth() {
    return requestJson("/api/health");
  }

  function fetchConversations() {
    return requestJson("/api/conversations");
  }

  function createConversation(title = "New Chat") {
    return requestJson("/api/conversations", {
      method: "POST",
      body: JSON.stringify({ title }),
    });
  }

  function fetchConversation(conversationId) {
    return requestJson(`/api/conversations/${encodeURIComponent(conversationId)}`);
  }

  function clearConversation(conversationId) {
    return requestJson(`/api/conversations/${encodeURIComponent(conversationId)}/clear`, {
      method: "POST",
    });
  }

  function deleteConversation(conversationId) {
    return requestJson(`/api/conversations/${encodeURIComponent(conversationId)}`, {
      method: "DELETE",
    });
  }

  function deleteAllConversations() {
    return requestJson("/api/conversations", { method: "DELETE" });
  }

  async function streamChat({ conversationId, message, retry = false, signal, onStart, onDelta, onDone, onError }) {
    const response = await fetch("/api/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        conversation_id: conversationId || null,
        message,
        retry,
      }),
      signal,
    });

    if (!response.ok) {
      const errData = await response.json().catch(() => ({}));
      throw new Error(errData.detail || `Server error (${response.status})`);
    }

    if (!response.body) {
      throw new Error("Streaming is not supported by this browser.");
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";
    let receivedDone = false;

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split("\n\n");
      buffer = frames.pop() || "";

      for (const frame of frames) {
        const lines = frame.split("\n");
        for (const line of lines) {
          if (!line.startsWith("data:")) continue;
          const jsonStr = line.slice(5).trim();
          if (!jsonStr) continue;

          let event;
          try {
            event = JSON.parse(jsonStr);
          } catch {
            continue;
          }

          if (event.type === "start" && onStart) {
            onStart(event);
          } else if (event.type === "delta" && onDelta) {
            onDelta(event.content || "");
          } else if (event.type === "done") {
            receivedDone = true;
            if (onDone) onDone(event);
          } else if (event.type === "error") {
            if (onError) onError(new Error(event.error || "Failed to generate response."));
            return;
          }
        }
      }
    }

    if (!receivedDone && onDone) {
      onDone(null);
    }
  }

  return {
    fetchHealth,
    fetchConversations,
    createConversation,
    fetchConversation,
    clearConversation,
    deleteConversation,
    deleteAllConversations,
    streamChat,
  };
})();
