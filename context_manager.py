import json
import os
from copy import deepcopy


SYSTEM_INSTRUCTIONS = """You are ContextAI, a thoughtful personal assistant.
Use the supplied user profile and recent conversation only when relevant. Be
clear about uncertainty and do not invent personal details. Answer the current
question directly, using prior context to understand references and follow-ups.
Return only valid JSON with this shape:
{"answer":"string","context_used":["string"],"suggestions":["string"]}
In context_used, briefly identify profile or conversation details that actually
influenced the answer. Suggestions should be concise and useful (zero to three)."""

PROFILE_FIELDS = (
    "name",
    "education",
    "technical_skills",
    "interests",
    "career_goals",
    "learning_objectives",
)
PROFILE_LABELS = {
    "name": "Name",
    "education": "Education",
    "technical_skills": "Technical skills",
    "interests": "Interests",
    "career_goals": "Career goals",
    "learning_objectives": "Current learning objectives",
}
PROFILE_FIELD_MAX_LENGTHS = {
    "name": 100,
    "education": 1000,
    "technical_skills": 1500,
    "interests": 1000,
    "career_goals": 1500,
    "learning_objectives": 1500,
}
MAX_QUESTION_LENGTH = 4000
DEFAULT_MESSAGE_LIMIT = 12
DEFAULT_CONTEXT_CHARACTER_LIMIT = 24000
MIN_CONTEXT_CHARACTER_LIMIT = 6000


def empty_profile():
    return {field: "" for field in PROFILE_FIELDS}


def validate_profile(profile):
    if not isinstance(profile, dict):
        raise ValueError("Profile must be an object.")

    clean_profile = empty_profile()
    for field in PROFILE_FIELDS:
        value = profile.get(field, "")
        if not isinstance(value, str):
            raise ValueError(f"{PROFILE_LABELS[field]} must be text.")
        value = value.strip()
        if len(value) > PROFILE_FIELD_MAX_LENGTHS[field]:
            raise ValueError(
                f"{PROFILE_LABELS[field]} must be "
                f"{PROFILE_FIELD_MAX_LENGTHS[field]} characters or fewer."
            )
        clean_profile[field] = value
    return clean_profile


def profile_has_content(profile):
    return any(str(profile.get(field, "")).strip() for field in PROFILE_FIELDS)


def get_message_limit():
    return _positive_setting("CONTEXT_MESSAGE_LIMIT", DEFAULT_MESSAGE_LIMIT)


def get_context_character_limit():
    return max(
        MIN_CONTEXT_CHARACTER_LIMIT,
        _positive_setting(
            "CONTEXT_MAX_CHARS", DEFAULT_CONTEXT_CHARACTER_LIMIT
        ),
    )


def _positive_setting(name, default):
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def select_relevant_messages(conversation, message_limit):
    """Keep only the newest messages; the limit applies to individual messages."""
    valid_messages = [
        message
        for message in conversation
        if isinstance(message, dict)
        and message.get("role") in ("user", "assistant")
        and isinstance(message.get("content"), str)
    ]
    return deepcopy(valid_messages[-message_limit:]) if message_limit else []


def _prompt_for(profile, messages, question):
    profile_context = (
        {
            PROFILE_LABELS[field]: profile[field]
            for field in PROFILE_FIELDS
            if profile.get(field)
        }
        if profile_has_content(profile)
        else {}
    )
    conversation_context = [
        {"role": message["role"], "content": message["content"]}
        for message in messages
    ]
    return (
        "Use the following context to answer the current question.\n"
        "USER PROFILE:\n"
        f"{json.dumps(profile_context, ensure_ascii=False)}\n"
        "RECENT CONVERSATION:\n"
        f"{json.dumps(conversation_context, ensure_ascii=False)}\n"
        "CURRENT QUESTION:\n"
        f"{question}"
    )


def combine_context(
    profile,
    conversation,
    question,
    message_limit=DEFAULT_MESSAGE_LIMIT,
    max_characters=DEFAULT_CONTEXT_CHARACTER_LIMIT,
):
    profile = validate_profile(profile)
    question = question.strip()
    if len(question) > MAX_QUESTION_LENGTH:
        raise ValueError(
            f"Question must be {MAX_QUESTION_LENGTH} characters or fewer."
        )
    messages = select_relevant_messages(conversation, message_limit)
    max_characters = max(MIN_CONTEXT_CHARACTER_LIMIT, int(max_characters))

    prompt = _prompt_for(profile, messages, question)
    # Trim oldest exchanges first, preserving the newest follow-up context.
    while len(prompt) > max_characters and messages:
        messages.pop(0)
        prompt = _prompt_for(profile, messages, question)

    # A very detailed profile should not make the configured context unbounded.
    if len(prompt) > max_characters and profile_has_content(profile):
        for field in reversed(PROFILE_FIELDS):
            while profile[field] and len(prompt) > max_characters:
                # JSON escaping can expand control characters, so remeasure after trimming.
                excess = len(prompt) - max_characters
                value = profile[field]
                reduction = min(len(value), max(1, (excess + 5) // 6))
                profile[field] = value[: len(value) - reduction]
                prompt = _prompt_for(profile, messages, question)
            if len(prompt) <= max_characters:
                break

    components = ["System instructions"]
    if profile_has_content(profile):
        components.append("User profile")
    if messages:
        components.append("Previous conversation")
    components.append("Current user question")

    inspector = {
        "profile": profile,
        "included_message_count": len(messages),
        "current_question": question,
        "components": components,
        "approximate_context_characters": len(SYSTEM_INSTRUCTIONS) + len(prompt),
        "message_limit": message_limit,
        "context_character_limit": max_characters,
        "profile_included": profile_has_content(profile),
    }
    return {
        "system_instruction": SYSTEM_INSTRUCTIONS,
        "prompt": prompt,
        "messages": messages,
        "inspector": inspector,
    }


def prepare_gemini_prompt(profile, conversation, question, **limits):
    """Public convenience function for callers that only need the model inputs."""
    return combine_context(profile, conversation, question, **limits)
