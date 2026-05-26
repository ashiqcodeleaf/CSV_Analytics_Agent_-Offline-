"""
nodes/graph_nodes.py
─────────────────────
The three LangGraph nodes.

  agent_node      ── Calls local Ollama model via HTTP to localhost
  tool_node       ── Executes chosen tool as pure Python function
  validator_node  ── Scores agent output against ground truth

Zero API keys. Zero internet. Everything runs locally.
"""

import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pandas as pd
from state import AgentState
from ollama_llm import call_ollama, parse_tool_response, DEFAULT_MODEL
from dataframe_tools import TOOL_REGISTRY, TOOL_DOCS
from agent_memory import load_memory, append_event

MAX_RETRIES = 5


def build_reason(parsed: dict) -> str:
    reason = parsed.get("reason")
    if reason:
        return str(reason)

    if "tool" in parsed:
        tool_name = parsed.get("tool", "tool")
        tool_args = parsed.get("args") or {}

        if tool_name == "sort_by":
            col = tool_args.get("col", "the target column")
            ascending = bool(tool_args.get("ascending", False))
            direction = "ascending" if ascending else "descending"
            return f"Sort by {col} in {direction} order to rank the rows before taking the next step."

        if tool_name == "top_n":
            n = tool_args.get("n", 1)
            return f"Keep the top {n} rows from the current DataFrame to narrow the result set."

        if tool_name == "group_sum":
            group_col = tool_args.get("group_col", "the grouping column")
            sum_col = tool_args.get("sum_col", "the summed column")
            return f"Group by {group_col} and sum {sum_col} to aggregate totals for comparison."

        if tool_name == "filter_rows":
            col = tool_args.get("col", "the filter column")
            val = tool_args.get("val", "the target value")
            return f"Filter rows where {col} matches {val} so only the relevant records remain."

        if tool_name == "select_cols":
            cols = tool_args.get("cols", [])
            return f"Keep only the important columns {cols} to focus the result."

        if tool_name == "compute_ratio":
            numerator = tool_args.get("numerator_col", "numerator")
            denominator = tool_args.get("denominator_col", "denominator")
            result_col = tool_args.get("result_col", "result")
            return f"Compute {result_col} as {numerator} divided by {denominator} to create the requested derived metric."

        return f"Use {tool_name} with the provided arguments to move the task toward the final answer."

    if "final_answer" in parsed:
        return "The result is complete, so no more tools are needed."

    return "No reason was provided by the model."


# ════════════════════════════════════════════════════════════════════
# System prompt builder
# ════════════════════════════════════════════════════════════════════

def build_system_prompt(df: pd.DataFrame) -> str:
    col_info = ", ".join(
        f"{col}({df[col].dtype})" for col in df.columns
    )
    sample = df.head(3).to_string(index=False)

    # Include recent memory (if any) to provide context across runs
    mem = load_memory()
    mem_block = ""
    if mem:
        # show up to the last 8 entries (newest last)
        recent = mem[-8:]
        lines = []
        for m in recent:
            ts = m.get("ts", "")
            if isinstance(m, dict) and m.get("type") == "run_result":
                task = m.get("task") or "(task)"
                ans = m.get("final_answer") or "(no answer)"
                tools = m.get("tool_sequence") or []
                lines.append(f"  - [{ts}] {task} -> {ans} (tools: {tools})")
            elif isinstance(m, dict) and "text" in m:
                lines.append(f"  - [{ts}] {m.get('text')}")
            else:
                # Fallback: stringify the entry
                lines.append(f"  - [{ts}] {str(m)}")
        mem_block = "MEMORY (recent):\n" + "\n".join(lines) + "\n\n"

    return f"""{mem_block}You are a data wrangling agent. You work with a pandas DataFrame.

DATAFRAME INFO:
  Columns : {col_info}
  Shape   : {df.shape[0]} rows × {df.shape[1]} columns

SAMPLE DATA (first 3 rows):
{sample}

{TOOL_DOCS}

STRICT RULES:
1. Respond ONLY with a single JSON object. No explanation text outside JSON.
2. To call a tool, use EXACTLY this format:
   {{"tool": "<tool_name>", "args": {{<key>: <value>, ...}}}}
3. Add a short "reason" field to every response that explains why that tool is the next step.
4. When you have the final answer (after tool results confirm it), use:
    {{"final_answer": "<your plain English answer here>", "reason": "<brief why this is final>"}}
5. Call ONE tool per response. Wait for its result before calling the next.
6. Do NOT call a tool if you already have the answer from previous results.
7. Column names are case-sensitive. Use exact names from DATAFRAME INFO.
"""


# ════════════════════════════════════════════════════════════════════
# Node 1 — Agent node  (Ollama LLM, fully local)
# ════════════════════════════════════════════════════════════════════

def agent_node(state: AgentState) -> dict:
    """
    Sends messages to local Ollama model.
    Parses JSON response to either:
      (a) set pending_tool + pending_args  → routes to tool_node
      (b) set final_answer                 → routes to END
    """
    df = state["current_df"]

    # Build conversation history
    messages = state.get("messages") or []

    if not messages:
        # First turn: inject system prompt + task
        messages = [
            {"role": "system",  "content": build_system_prompt(df)},
            {"role": "user",    "content": f"Task: {state['task']}"},
        ]

    # Append error feedback from last failed tool call
    if state.get("error_message"):
        messages.append({
            "role": "user",
            "content": (
                f"The last tool call failed: {state['error_message']}\n"
                "Please try a different tool or different arguments."
            ),
        })

    # Call local Ollama
    print(f"\n{'='*80}", flush=True)
    print(f"[LLM INPUT — {len(messages)} messages]", flush=True)
    print(f"{'='*80}", flush=True)
    for i, msg in enumerate(messages, 1):
        role = msg.get("role", "?").upper()
        content = msg.get("content", "")
        if len(content) > 1000:
            content_display = content[:1000] + f"\n... ({len(content)-1000} more chars)"
        else:
            content_display = content
        print(f"\n[{i}] {role}:", flush=True)
        print(content_display, flush=True)
    
    raw_response = call_ollama(messages, model=DEFAULT_MODEL)

    print(f"\n{'='*80}", flush=True)
    print(f"[LLM OUTPUT — raw response]", flush=True)
    print(f"{'='*80}", flush=True)
    print(raw_response, flush=True)

    # Append assistant reply to history
    messages.append({"role": "assistant", "content": raw_response})

    # Parse what the model wants to do
    parsed = parse_tool_response(raw_response)
    
    print(f"\n{'='*80}", flush=True)
    print(f"[LLM PARSED RESPONSE]", flush=True)
    print(f"{'='*80}", flush=True)
    print(f"{parsed}", flush=True)
    
    reason = build_reason(parsed)

    if "tool" in parsed:
        tool_name = parsed.get("tool", "")
        tool_args = parsed.get("args", {})

        print("\n[agent] chose tool:", tool_name, flush=True)
        print(f"[agent] reason: {reason}", flush=True)

    if "final_answer" in parsed:
        print("\n[agent] final answer selected", flush=True)
        print(f"[agent] reason: {reason}", flush=True)
        # Persist the final answer into structured agent memory for future runs
        try:
            event = {
                "type": "run_result",
                "task": state.get("task"),
                "final_answer": parsed.get("final_answer"),
                "tool_sequence": [t.get("tool") for t in (state.get("tool_call_log") or [])],
                "tool_log": state.get("tool_call_log") or [],
                "final_df_rows": len(df) if df is not None else None,
            }
            append_event(event)
        except Exception as e:
            print(f"[memory] append failed: {e}", flush=True)

        return {
            "messages":      messages,
            "final_answer":  parsed["final_answer"],
            "final_df":      df,
            "pending_tool":  None,
            "pending_args":  None,
            "error_message": None,
        }

    elif "tool" in parsed:
        # Validate tool name exists
        if tool_name not in TOOL_REGISTRY:
            known = list(TOOL_REGISTRY.keys())
            messages.append({
                "role": "user",
                "content": f"Unknown tool '{tool_name}'. Available tools: {known}. Try again.",
            })
            return {
                "messages":      messages,
                "error_message": f"Unknown tool '{tool_name}'",
                "retry_count":   state.get("retry_count", 0) + 1,
                "pending_tool":  None,
                "pending_args":  None,
            }

        return {
            "messages":      messages,
            "pending_tool":  tool_name,
            "pending_args":  tool_args,
            "error_message": None,
        }

    else:
        # Model returned JSON but with unexpected keys
        messages.append({
            "role": "user",
            "content": (
                'Your response must contain either "tool" or "final_answer" key. '
                'Example: {"tool": "sort_by", "args": {"col": "sales"}} or '
                '{"final_answer": "The answer is..."}'
            ),
        })
        return {
            "messages":      messages,
            "error_message": "Unexpected JSON shape from model",
            "retry_count":   state.get("retry_count", 0) + 1,
            "pending_tool":  None,
            "pending_args":  None,
        }


# ════════════════════════════════════════════════════════════════════
# Node 2 — Tool executor node  (pure local Python)
# ════════════════════════════════════════════════════════════════════

def tool_node(state: AgentState) -> dict:
    """
    Executes the pending tool call as a pure local Python function.
    Updates current_df with the result.
    Feeds result preview back into message history for the agent.
    """
    tool_name = state.get("pending_tool")
    tool_args = state.get("pending_args") or {}

    if not tool_name:
        return {}

    log_entry = {"tool": tool_name, "args": tool_args, "log": "", "error": None}

    print(f"\n[tool] running {tool_name} with args {tool_args}", flush=True)

    try:
        fn         = TOOL_REGISTRY[tool_name]
        result_df, log_str = fn(state["current_df"], **tool_args)
        log_entry["log"] = log_str

        print(f"[tool] output: {log_str}", flush=True)

        # Show full result preview to agent in next turn
        preview = result_df.to_string(index=False)
        print(f"[tool] preview ({len(result_df)} rows):\n{preview}\n", flush=True)
        tool_result_msg = {
            "role": "user",
            "content": (
                f"Tool result for {tool_name}:\n"
                f"{log_str}\n\n"
                f"Current DataFrame ({len(result_df)} rows):\n{preview}\n\n"
                "Now decide: call another tool or give your final_answer as JSON."
            ),
        }

        tool_call_log = list(state.get("tool_call_log") or []) + [log_entry]
        messages      = list(state.get("messages") or []) + [tool_result_msg]

        return {
            "current_df":    result_df,
            "tool_call_log": tool_call_log,
            "messages":      messages,
            "error_message": None,
            "pending_tool":  None,
            "pending_args":  None,
        }

    except (ValueError, KeyError, TypeError) as e:
        log_entry["error"] = str(e)
        tool_call_log = list(state.get("tool_call_log") or []) + [log_entry]

        print(f"[tool] error: {e}", flush=True)

        error_msg = {
            "role": "user",
            "content": (
                f"Tool '{tool_name}' failed with error: {e}\n"
                "Fix the arguments and try again, or use a different tool."
            ),
        }
        messages = list(state.get("messages") or []) + [error_msg]

        return {
            "tool_call_log": tool_call_log,
            "messages":      messages,
            "error_message": str(e),
            "retry_count":   state.get("retry_count", 0) + 1,
            "pending_tool":  None,
            "pending_args":  None,
        }


# ════════════════════════════════════════════════════════════════════
# Node 3 — Validator node  (pure local scoring)
# ════════════════════════════════════════════════════════════════════

def validator_node(state: AgentState, expected: dict) -> dict:
    """
    Scores the agent's final answer against ground truth.

    expected keys:
      expected_values    : list[str]  — values that should appear in result
      expected_top_item  : str|None   — the expected first/top result
      expected_row_count : int|None   — expected number of output rows
      valid_tools        : list[str]  — tools that are correct for this task
      optimal_tool_count : int        — minimum tools needed for perfect plan
    """
    final_answer = (state.get("final_answer") or "").lower()
    _fdf         = state.get("final_df")
    final_df     = _fdf if (_fdf is not None and not (isinstance(_fdf, pd.DataFrame) and _fdf.empty)) else pd.DataFrame()
    tool_log     = state.get("tool_call_log") or []

    score = {
        "task":              state["task"],
        "final_answer":      state.get("final_answer", ""),
        "final_df_rows":     len(final_df),
        "tool_sequence":     [t["tool"] for t in tool_log],
        "total_tool_calls":  len(tool_log),
        "error_count":       0,
        # Scoring signals
        "correct_answer":    False,
        "value_hit_rate":    0.0,
        "top_item_correct":  False,
        "row_count_correct": False,
        "used_valid_tools":  True,
        "no_errors":         True,
        "tool_efficiency":   1.0,
        "score":             0.0,
    }

    # ── 1. Expected values hit rate ────────────────────────────────
    expected_values = expected.get("expected_values", [])
    hits = 0
    for val in expected_values:
        val_lower = str(val).lower()
        in_answer = val_lower in final_answer
        in_df = (
            not final_df.empty and
            final_df.astype(str)
                    .apply(lambda col: col.str.lower().str.contains(val_lower, regex=False))
                    .any().any()
        )
        if in_answer or in_df:
            hits += 1

    if expected_values:
        score["value_hit_rate"]  = round(hits / len(expected_values), 2)
        score["correct_answer"]  = hits == len(expected_values)
    else:
        score["value_hit_rate"]  = 1.0
        score["correct_answer"]  = True

    # ── 2. Top item ────────────────────────────────────────────────
    expected_top = expected.get("expected_top_item")
    if expected_top:
        in_ans = expected_top.lower() in final_answer
        in_df  = (
            not final_df.empty and
            final_df.iloc[0].astype(str).str.lower()
                            .str.contains(expected_top.lower(), regex=False).any()
        )
        score["top_item_correct"] = in_ans or in_df
    else:
        score["top_item_correct"] = True

    # ── 3. Row count ───────────────────────────────────────────────
    expected_rows = expected.get("expected_row_count")
    score["row_count_correct"] = (
        True if expected_rows is None else len(final_df) == expected_rows
    )

    # ── 4. Tool validity + error count ────────────────────────────
    valid_tools = expected.get("valid_tools", list(TOOL_REGISTRY.keys()))
    for entry in tool_log:
        if entry["tool"] not in valid_tools:
            score["used_valid_tools"] = False
        if entry["error"]:
            score["no_errors"]  = False
            score["error_count"] += 1

    # ── 5. Tool efficiency ─────────────────────────────────────────
    optimal = expected.get("optimal_tool_count", 2)
    actual  = score["total_tool_calls"]
    if actual == 0:
        score["tool_efficiency"] = 0.0
    elif actual <= optimal:
        score["tool_efficiency"] = 1.0
    else:
        score["tool_efficiency"] = round(optimal / actual, 2)

    # ── 6. Composite score 0–100 ───────────────────────────────────
    weights = {
        "correct_answer":    0.40,
        "top_item_correct":  0.20,
        "row_count_correct": 0.15,
        "used_valid_tools":  0.10,
        "no_errors":         0.10,
        "tool_efficiency":   0.05,
    }
    composite = sum(
        float(score[k]) * w for k, w in weights.items()
    )
    score["score"] = round(composite * 100, 1)

    return {"score": score}
