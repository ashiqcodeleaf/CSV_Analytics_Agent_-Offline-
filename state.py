"""
nodes/state.py
──────────────
Shared state TypedDict that flows between every node in the LangGraph.
LangGraph merges partial dict updates returned by each node into this state.
"""

from typing import TypedDict, Optional, Any
import pandas as pd


class AgentState(TypedDict):
    # ── Input ─────────────────────────────────
    task: str                         # Natural-language task
    original_df: pd.DataFrame         # Source data — never mutated

    # ── Working state ─────────────────────────
    current_df: pd.DataFrame          # Mutates with each tool call
    tool_call_log: list               # [{"tool", "args", "log", "error"}]
    messages: list                    # Raw dicts: role/content for Ollama

    # ── Pending tool call ─────────────────────
    pending_tool: Optional[str]       # Tool name to execute next
    pending_args: Optional[dict]      # Args for that tool

    # ── Output ────────────────────────────────
    final_answer: Optional[str]
    final_df: Optional[pd.DataFrame]

    # ── Control ───────────────────────────────
    retry_count: int
    error_message: Optional[str]
    score: Optional[dict]
