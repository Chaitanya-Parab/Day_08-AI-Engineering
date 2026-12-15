# ContextAI — Smart Personal Assistant

ContextAI is a small Flask web application that demonstrates **context engineering**: building a useful, bounded set of instructions, personal details, recent conversation, and the current question before asking a generative AI model to respond.

## What is context engineering?

Context engineering is the practice of selecting and structuring the information an AI model needs for a particular request. A normal chatbot may see only the latest prompt; a context-aware assistant can also use relevant profile details and recent messages. That helps it answer follow-ups and tailor advice without sending an unlimited transcript on every request.

## How it works

1. The browser sends the current question to `POST /api/chat`.
2. `context_manager.py` loads and validates the profile and selects only the newest configured number of messages. It assembles the prompt and a safe-to-display context snapshot.
3. `gemini_service.py` sends the prompt and system instructions to Gemini through Google's official `google-genai` SDK, requesting a JSON response with a fixed schema.
4. The backend validates the model response before saving or returning it.
5. `storage.py` persists the profile and messages as JSON files in `data/`. The chat and context inspector are restored after refresh.

Context assembly stays separate from model/API integration. The inspector reports the profile, message count, current question, context components, and approximate character size used for the most recent request. It never includes API credentials.

## Context engineering workflow

```text
System instructions
        + user profile (if present)
        + newest conversation messages (bounded by configuration)
        + current question
        ↓
Context manager builds a bounded prompt + inspector snapshot
        ↓
Gemini generates schema-constrained JSON
        ↓
Backend validates → UI renders answer, context used, suggestions
```

The backend defaults to the latest 12 individual messages and a prompt budget of 24,000 characters. Older messages are removed first if the context budget is exceeded. Profile inputs, question length, and API responses are validated. Rate limits and configuration/API failures return clear HTTP errors rather than fabricated answers.

## Technology stack

- Frontend: HTML5, CSS3, and vanilla JavaScript
- Backend: Python and Flask
- AI: Google Gemini using the official `google-genai` Python SDK
- Local persistence: JSON files
- Configuration: `python-dotenv` and environment variables

## Installation and configuration (Windows)

Open PowerShell in the project folder:

```powershell
cd "C:\Users\Chaitanya\Desktop\30 days AI challenge\Day 08"
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

If PowerShell blocks activation, use the venv interpreter directly for the commands below:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Edit `.env` and set `GEMINI_API_KEY` to your own Google AI Studio API key. Do not commit `.env` or put the key in frontend code. The `.env.example` file contains variable names only.

Configuration options:

| Variable | Default | Description |
|---|---|---|
| `GEMINI_API_KEY` | (unset) | Required Gemini API key |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini model name |
| `FLASK_HOST` | `127.0.0.1` | Local bind address |
| `FLASK_PORT` | `5000` | Local port |
| `FLASK_DEBUG` | `false` | Enable Flask debug mode for local development only |
| `CONTEXT_MESSAGE_LIMIT` | `12` | Maximum previous individual messages included |
| `CONTEXT_MAX_CHARS` | `24000` | Approximate maximum prompt length |

## Run locally

From the activated virtual environment, run:

```powershell
python app.py
```

Then open <http://127.0.0.1:5000>. To stop the server, press `Ctrl+C` in the terminal.

## Try these example questions

1. Without filling out the profile: “What are some good habits for learning a new skill?”
2. Add your skills and goals, then ask: “Suggest a practical project that would help me work toward my career goal.”
3. Follow up: “Can you break the second step into a one-week plan?”
4. Refresh the browser; the conversation should still be there.
5. Use **Clear conversation**; the messages and conversation context should be reset while your profile remains saved.
6. Open **Context inspector** to see the last request's profile, selected-message count, components, question, and approximate size.

An invalid/missing API key produces a configuration message in the UI. A malformed model response is rejected by backend validation and is not shown as raw JSON.

## API routes

| Method | Route | Purpose |
|---|---|---|
| `GET` | `/api/profile` | Load saved profile |
| `POST` | `/api/profile` | Validate and save profile |
| `POST` | `/api/chat` | Assemble context and generate a structured answer |
| `GET` | `/api/history` | Load persisted messages |
| `DELETE` | `/api/history` | Clear conversation memory |
| `GET` | `/api/context` | Load the latest inspector snapshot |
