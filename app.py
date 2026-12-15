import os
from datetime import datetime, timezone

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request

load_dotenv()

import context_manager
import storage
from gemini_service import (
    GeminiAPIError,
    GeminiConfigurationError,
    GeminiResponseError,
    generate_response,
)

app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False


def _json_body():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return None
    return body


def _error(message, status):
    return jsonify({"error": message}), status


def _context_settings():
    return (
        context_manager.get_message_limit(),
        context_manager.get_context_character_limit(),
    )


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/profile")
def get_profile():
    try:
        return jsonify({"profile": storage.load_profile()})
    except storage.StorageError:
        app.logger.exception("Unable to load the user profile")
        return _error("The saved profile could not be read.", 500)


@app.post("/api/profile")
def update_profile():
    body = _json_body()
    if body is None or not isinstance(body.get("profile"), dict):
        return _error("Send a profile object as JSON.", 400)

    try:
        profile = context_manager.validate_profile(body["profile"])
        storage.save_profile(profile)
        return jsonify({"profile": profile})
    except ValueError as exc:
        return _error(str(exc), 400)
    except storage.StorageError:
        app.logger.exception("Unable to save the user profile")
        return _error("The profile could not be saved.", 500)


@app.post("/api/chat")
def chat():
    body = _json_body()
    question = body.get("question") if body else None
    if not isinstance(question, str) or not question.strip():
        return _error("Enter a question before sending.", 400)
    question = question.strip()
    if len(question) > context_manager.MAX_QUESTION_LENGTH:
        return _error(
            "Your question is too long. Keep it under "
            f"{context_manager.MAX_QUESTION_LENGTH} characters.",
            400,
        )

    try:
        memory = storage.load_memory()
        profile = storage.load_profile()
        message_limit, context_character_limit = _context_settings()
        context = context_manager.combine_context(
            profile=profile,
            conversation=memory["messages"],
            question=question,
            message_limit=message_limit,
            max_characters=context_character_limit,
        )
        # Save this exact snapshot so the inspector reflects the request just sent.
        storage.save_memory(memory["messages"], context["inspector"])
    except storage.StorageError:
        app.logger.exception("Unable to load conversation context")
        return _error("Saved conversation data could not be read.", 500)

    try:
        result = generate_response(context["prompt"])
    except GeminiConfigurationError:
        return _error(
            "Gemini is not configured. Add GEMINI_API_KEY to your local .env file.",
            503,
        )
    except GeminiResponseError:
        app.logger.exception("Gemini returned an invalid structured response")
        return _error(
            "The AI response could not be validated. Please try again.",
            502,
        )
    except GeminiAPIError as exc:
        app.logger.error(
            "Gemini request failed (http_status=%s, api_status=%s, error_type=%s)",
            exc.status_code or "unknown",
            exc.api_status or "unknown",
            exc.error_type or "unknown",
        )
        if exc.status_code in (401, 403):
            return _error(
                "Gemini rejected the credentials or access. Check GEMINI_API_KEY "
                "in .env, confirm the key is active, and restart the Flask server.",
                502,
            )
        if exc.status_code == 400:
            return _error(
                "Gemini rejected the request. Check GEMINI_MODEL in .env and use "
                "a model that supports structured JSON responses.",
                502,
            )
        if exc.status_code == 404:
            return _error(
                "Gemini could not find the configured model. Check GEMINI_MODEL "
                "in .env and restart the Flask server.",
                502,
            )
        if exc.status_code == 429:
            return _error("Gemini is rate-limiting requests. Please wait and retry.", 429)
        if isinstance(exc.status_code, int) and exc.status_code >= 500:
            return _error(
                "The Gemini service is temporarily unavailable. Please try again shortly.",
                502,
            )
        return _error("Gemini could not complete the request. Please try again.", 502)

    timestamp = datetime.now(timezone.utc).isoformat()
    messages = memory["messages"] + [
        {"role": "user", "content": question, "timestamp": timestamp},
        {
            "role": "assistant",
            "content": result["answer"],
            "context_used": result["context_used"],
            "suggestions": result["suggestions"],
            "timestamp": timestamp,
        },
    ]
    try:
        storage.save_memory(messages, context["inspector"])
    except storage.StorageError:
        app.logger.exception("Unable to save the conversation")
        return _error(
            "The response was generated, but the conversation could not be saved.",
            500,
        )

    return jsonify(
        {
            "message": messages[-1],
            "context": context["inspector"],
        }
    )


@app.get("/api/history")
def get_history():
    try:
        return jsonify({"messages": storage.load_memory()["messages"]})
    except storage.StorageError:
        app.logger.exception("Unable to load conversation history")
        return _error("Saved conversation history could not be read.", 500)


@app.delete("/api/history")
def clear_history():
    try:
        storage.clear_memory()
        return jsonify({"messages": []})
    except storage.StorageError:
        app.logger.exception("Unable to clear conversation history")
        return _error("Conversation history could not be cleared.", 500)


@app.get("/api/context")
def get_context():
    try:
        memory = storage.load_memory()
        last_context = memory.get("last_context")
        if last_context is None:
            message_limit, context_character_limit = _context_settings()
            last_context = context_manager.combine_context(
                profile=storage.load_profile(),
                conversation=memory["messages"],
                question="",
                message_limit=message_limit,
                max_characters=context_character_limit,
            )["inspector"]
        return jsonify({"context": last_context})
    except storage.StorageError:
        app.logger.exception("Unable to load context inspector data")
        return _error("Context inspector data could not be read.", 500)


if __name__ == "__main__":
    app.run(
        host=os.getenv("FLASK_HOST", "127.0.0.1"),
        port=int(os.getenv("FLASK_PORT", "5000")),
        debug=os.getenv("FLASK_DEBUG", "false").lower() == "true",
    )
