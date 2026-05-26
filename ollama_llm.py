"""
nodes/ollama_llm.py
────────────────────
Wraps Ollama's local REST endpoint (http://localhost:11434).
NO API KEY. NO INTERNET. Model runs on your machine.

How tool calling works without native function calling:
  - System prompt defines tools with JSON format examples
  - We ask the model to reply ONLY with a JSON block
  - We parse the JSON to extract tool name + args
  - If JSON has "final_answer" key → agent is done

Supported models (install with `ollama pull <name>`):
  - llama3.2      (fast, 3B, good for tool use)
  - llama3.1      (8B, more accurate)
  - mistral       (7B, very good JSON output)
  - qwen2.5       (7B, strong reasoning)
  - deepseek-r1   (reasoning model)
  - phi4          (small but capable)
"""

import json
import re
import requests
from typing import Optional

# ── Config ────────────────────────────────────────────────────────────────────
OLLAMA_BASE_URL = "http://localhost:11434"
DEFAULT_MODEL   = "llama3.2"          # Change to any model you have pulled
TEMPERATURE     = 0.0                 # 0 = deterministic, best for tool use
MAX_TOKENS      = 512
# ─────────────────────────────────────────────────────────────────────────────


def check_ollama_running() -> bool:
    """Return True if Ollama server is reachable."""
    try:
        r = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=3)
        return r.status_code == 200
    except Exception:
        return False


def list_available_models() -> list[str]:
    """Return list of locally available model names."""
    try:
        r = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=3)
        data = r.json()
        return [m["name"] for m in data.get("models", [])]
    except Exception:
        return []


def call_ollama(
    messages: list[dict],
    model: str = DEFAULT_MODEL,
    temperature: float = TEMPERATURE,
) -> str:
    """
    Send messages to local Ollama model and return the raw response string.

    messages format: [{"role": "system"|"user"|"assistant", "content": "..."}]

    Ollama /api/chat endpoint:
      POST http://localhost:11434/api/chat
      Body: {"model": "...", "messages": [...], "stream": false, "options": {...}}
    """
    payload = {
        "model":    model,
        "messages": messages,
        "stream":   False,
        "options": {
            "temperature": temperature,
            "num_predict": MAX_TOKENS,
        },
        "format": "json",   # Forces model to output valid JSON (Ollama 0.1.14+)
    }

    try:
        response = requests.post(
            f"{OLLAMA_BASE_URL}/api/chat",
            json=payload,
            timeout=120,   # Local models can be slow on first token
        )
        response.raise_for_status()
        data = response.json()
        return data["message"]["content"]

    except requests.exceptions.ConnectionError:
        raise RuntimeError(
            "Cannot connect to Ollama. Make sure it is running:\n"
            "  ollama serve\n"
            "Then pull a model:\n"
            f"  ollama pull {model}"
        )
    except requests.exceptions.Timeout:
        raise RuntimeError("Ollama request timed out. Try a smaller model.")
    except Exception as e:
        raise RuntimeError(f"Ollama call failed: {e}")


def parse_tool_response(raw: str) -> dict:
    """
    Parse the model's JSON response into one of two shapes:

      Tool call:    {"tool": "sort_by",   "args": {"col": "sales"}}
      Final answer: {"final_answer": "Top 3 products are Laptop Pro, ..."}

    Handles common model quirks:
      - JSON wrapped in ```json ... ``` fences
      - Extra text before/after the JSON block
      - Single quotes instead of double quotes
    """
    # Strip markdown fences
    raw = re.sub(r"```json\s*", "", raw)
    raw = re.sub(r"```\s*",     "", raw)
    raw = raw.strip()

    # Extract first {...} block
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        # Model gave plain text — treat as final answer
        return {"final_answer": raw.strip()}

    json_str = match.group(0)

    # Fix single quotes → double quotes (some models do this)
    json_str = json_str.replace("'", '"')

    try:
        parsed = json.loads(json_str)
    except json.JSONDecodeError:
        # Last resort: return as final answer
        return {"final_answer": raw.strip()}

    return parsed
