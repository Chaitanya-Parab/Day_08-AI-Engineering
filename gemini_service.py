import json
import os

from context_manager import SYSTEM_INSTRUCTIONS


RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "answer": {"type": "STRING"},
        "context_used": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
        "suggestions": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
    },
    "required": ["answer", "context_used", "suggestions"],
}


class GeminiConfigurationError(Exception):
    pass


class GeminiResponseError(Exception):
    pass


class GeminiAPIError(Exception):
    def __init__(self, status_code=None, api_status=None, error_type=None):
        super().__init__("The Gemini API request failed.")
        self.status_code = status_code
        self.api_status = api_status
        self.error_type = error_type


def validate_model_response(raw_response):
    if not isinstance(raw_response, str) or not raw_response.strip():
        raise GeminiResponseError("Gemini returned an empty response.")
    try:
        payload = json.loads(raw_response)
    except (json.JSONDecodeError, TypeError) as exc:
        raise GeminiResponseError("Gemini returned malformed JSON.") from exc

    if not isinstance(payload, dict):
        raise GeminiResponseError("Gemini response must be a JSON object.")
    answer = payload.get("answer")
    context_used = payload.get("context_used")
    suggestions = payload.get("suggestions")
    if (
        not isinstance(answer, str)
        or not answer.strip()
        or not isinstance(context_used, list)
        or not all(isinstance(item, str) for item in context_used)
        or not isinstance(suggestions, list)
        or not all(isinstance(item, str) for item in suggestions)
    ):
        raise GeminiResponseError("Gemini response did not match the required schema.")

    return {
        "answer": answer.strip(),
        "context_used": [item.strip() for item in context_used if item.strip()],
        "suggestions": [item.strip() for item in suggestions if item.strip()][:3],
    }


def generate_response(prompt):
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key.lower() in ("your_api_key_here", "replace_me"):
        raise GeminiConfigurationError("GEMINI_API_KEY is not configured.")

    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    if not model:
        raise GeminiConfigurationError("GEMINI_MODEL cannot be empty.")

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTIONS,
                response_mime_type="application/json",
                response_schema=RESPONSE_SCHEMA,
                temperature=0.7,
            ),
        )
    except ImportError as exc:
        raise GeminiConfigurationError(
            "Install the required google-genai package."
        ) from exc
    except Exception as exc:
        status_code = getattr(exc, "status_code", None)
        if status_code is None:
            status_code = getattr(exc, "code", None)
        if isinstance(status_code, str) and status_code.isdigit():
            status_code = int(status_code)
        api_status = getattr(exc, "status", None)
        if not isinstance(api_status, str):
            api_status = None
        raise GeminiAPIError(
            status_code=status_code,
            api_status=api_status,
            error_type=type(exc).__name__,
        ) from exc

    try:
        return validate_model_response(response.text)
    except GeminiResponseError:
        raise
    except Exception as exc:
        raise GeminiResponseError("Unable to read Gemini's structured response.") from exc
