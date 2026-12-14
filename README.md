# Mini AI Chatbot

A lightweight, modern, ChatGPT-inspired full-stack AI chatbot built with **FastAPI**, **SQLite**, and clean **HTML/CSS/JavaScript**.

## Features

- **Real-Time Streaming Chat**: Token-by-token responses via Server-Sent Events (SSE) with a typing indicator and blinking cursor.
- **Multi-Provider LLM Support**: Works with **Google Gemini** (`gemini-3.5-flash-lite`, etc.) and **OpenAI-compatible APIs** (OpenAI, Groq, OpenRouter, or local Ollama).
- **Built-in Demo Mode**: Works immediately out of the box even before an API key is configured, with a clear status badge and banner.
- **Persistent Chat History**: Conversations and timestamps are stored locally in SQLite (`data/chatbot.db`) and listed in a collapsible sidebar.
- **Modern UI/UX**:
  - Dark & Light theme toggle (saved in `localStorage`)
  - Responsive desktop sidebar & mobile drawer
  - Welcome screen with starter prompt cards
  - Markdown rendering & fenced code blocks with one-click **Copy** buttons
  - Copy button on every AI response + message timestamps
  - Smart auto-scroll with a floating "Scroll to bottom" button
  - Clear current chat, delete single conversations, or clear all history
  - **Enter** to send, **Shift+Enter** for a new line, **Stop** button to cancel generation, and **Retry** on errors
- **Secure Key Handling**: API keys live strictly in `.env` on the backend and are never exposed to the browser.

## Project Structure

```text
.
├── backend/
│   ├── __init__.py
│   ├── config.py        # Loads .env settings securely
│   ├── llm_client.py    # Streaming client for Gemini, OpenAI-compatible & Demo Mode
│   ├── main.py          # FastAPI routes, SSE streaming & static file serving
│   └── storage.py       # SQLite persistence for conversations and messages
├── frontend/
│   ├── index.html       # Main app shell & welcome screen
│   ├── css/
│   │   └── styles.css   # Dark/Light theme & responsive layout
│   └── js/
│       ├── api.js       # REST + SSE streaming client
│       ├── app.js       # App state & event controller
│       ├── markdown.js  # Safe Markdown & code-block renderer
│       └── ui.js        # DOM helpers, copy actions, theme & scroll
├── tests/
│   └── test_app.py      # Automated API & streaming tests
├── .env.example         # Environment variable template
├── .gitignore
├── requirements.txt
└── README.md
```

## Quick Start

### 1. Create and activate a virtual environment (recommended)

On Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

On macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure environment variables

Copy `.env.example` to `.env` (already created for you locally) and add your API key:

```env
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.5-flash-lite
GEMINI_API_KEY=your_gemini_api_key_here
DEMO_MODE=auto
```

> **Tip:** To use OpenAI, Groq, OpenRouter, or Ollama instead, set `LLM_PROVIDER=openai`, `LLM_MODEL=...`, `OPENAI_API_KEY=...`, and optionally `LLM_BASE_URL=...`.  
> If `GEMINI_API_KEY` is left blank while `DEMO_MODE=auto`, the app runs in **Demo Mode** so you can test the entire interface immediately.

### 4. Start the server

```bash
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

Then open your browser at:

**http://127.0.0.1:8000**

## Running Tests

```bash
pytest -v
```
