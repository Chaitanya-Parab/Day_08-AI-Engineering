import json
import os
import tempfile
from pathlib import Path

from context_manager import empty_profile, validate_profile


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("CONTEXTAI_DATA_DIR", str(BASE_DIR / "data")))
PROFILE_PATH = DATA_DIR / "profile.json"
MEMORY_PATH = DATA_DIR / "memory.json"


class StorageError(Exception):
    pass


def _read_json(path, default):
    try:
        with path.open("r", encoding="utf-8") as file:
            return json.load(file)
    except FileNotFoundError:
        return default
    except (OSError, json.JSONDecodeError) as exc:
        raise StorageError(f"Unable to read {path.name}.") from exc


def _write_json(path, payload):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary_path = tempfile.mkstemp(
            prefix=f".{path.stem}-", suffix=".tmp", dir=str(path.parent)
        )
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                json.dump(payload, file, ensure_ascii=False, indent=2)
                file.write("\n")
            os.replace(temporary_path, path)
        finally:
            if os.path.exists(temporary_path):
                os.unlink(temporary_path)
    except OSError as exc:
        raise StorageError(f"Unable to write {path.name}.") from exc


def load_profile():
    profile = _read_json(PROFILE_PATH, empty_profile())
    if not isinstance(profile, dict):
        raise StorageError("Saved profile must be a JSON object.")
    try:
        return validate_profile(profile)
    except ValueError as exc:
        raise StorageError("Saved profile contains invalid values.") from exc


def save_profile(profile):
    _write_json(PROFILE_PATH, profile)


def load_memory():
    memory = _read_json(MEMORY_PATH, {"messages": [], "last_context": None})
    # Accept an older plain-list memory file while normalizing new writes.
    if isinstance(memory, list):
        return {"messages": memory, "last_context": None}
    if not isinstance(memory, dict) or not isinstance(memory.get("messages"), list):
        raise StorageError("Saved memory must contain a messages list.")
    if memory.get("last_context") is not None and not isinstance(
        memory["last_context"], dict
    ):
        raise StorageError("Saved context snapshot must be an object.")
    return {
        "messages": memory["messages"],
        "last_context": memory.get("last_context"),
    }


def save_memory(messages, last_context=None):
    _write_json(
        MEMORY_PATH,
        {"messages": messages, "last_context": last_context},
    )


def clear_memory():
    save_memory([], None)
