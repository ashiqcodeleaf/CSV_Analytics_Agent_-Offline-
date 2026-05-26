"""
Simple file-backed agent memory.

Stores a list of short string memory entries in `agent_memory.json` next
to the package. Exposes helpers to load, append, and clear memory.
"""

import json
import os
from datetime import datetime

BASE_DIR = os.path.dirname(__file__)
MEMORY_FILE = os.path.join(BASE_DIR, "agent_memory.json")
MAX_ENTRIES = 200


def _ensure_file():
    if not os.path.exists(MEMORY_FILE):
        with open(MEMORY_FILE, "w", encoding="utf-8") as fh:
            json.dump([], fh)


def load_memory() -> list:
    """Return list of memory entries (oldest → newest)."""
    try:
        _ensure_file()
        with open(MEMORY_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def append_memory(entry):
    """Append an entry to memory (keeps MAX_ENTRIES).

    Accepts either a plain string or a dict (structured event). If a dict
    is provided, it is stored as-is with a timestamp added if missing.
    For backward compatibility, string entries are stored as
    {"ts":..., "text": "..."}.
    """
    try:
        _ensure_file()
        memories = load_memory()
        ts = datetime.utcnow().isoformat() + "Z"

        if isinstance(entry, dict):
            e = dict(entry)
            if "ts" not in e:
                e["ts"] = ts
            memories.append(e)
        else:
            memories.append({"ts": ts, "text": str(entry)})

        # trim oldest
        if len(memories) > MAX_ENTRIES:
            memories = memories[-MAX_ENTRIES:]

        with open(MEMORY_FILE, "w", encoding="utf-8") as fh:
            json.dump(memories, fh, indent=2, ensure_ascii=False)
    except Exception:
        # best-effort; do not raise from agent runtime
        pass


def append_event(event: dict):
    """Append a structured event (dict) to memory.

    Convenience wrapper around `append_memory` that enforces the event is
    a dict and ensures a timestamp is added.
    """
    if not isinstance(event, dict):
        raise TypeError("event must be a dict")
    append_memory(event)


def clear_memory():
    """Clear all stored memory entries."""
    try:
        with open(MEMORY_FILE, "w", encoding="utf-8") as fh:
            json.dump([], fh)
    except Exception:
        pass
