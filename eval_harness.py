"""
eval/eval_harness.py
─────────────────────
Runs 5 data wrangling tasks through the LangGraph agent.
Scores each with validator_node.
Prints a colour-coded eval report.

Run:
  cd csv_agent_local
  python eval/eval_harness.py

Prerequisites:
  1. Install Ollama:  https://ollama.com/download
  2. Start server:    ollama serve
  3. Pull a model:    ollama pull llama3.2
  4. Run this script — no API key needed.
"""

import contextlib
import io
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pandas as pd
from graph               import build_graph
from graph_nodes   import validator_node
from ollama_llm    import check_ollama_running, list_available_models, DEFAULT_MODEL, parse_tool_response


# ════════════════════════════════════════════════════════════════════
# Task suite with ground truth
# ════════════════════════════════════════════════════════════════════

TASKS = [
    {
        "id":   "T1",
        "task": "What are the top 3 products by sales?",
        "expected": {
            "expected_values":    ["Laptop Pro", "Monitor 4K", "Standing Desk"],
            "expected_top_item":  "Laptop Pro",
            "expected_row_count": 3,
            "valid_tools":        ["sort_by", "top_n", "select_cols"],
            "optimal_tool_count": 2,
        },
    },
    {
        "id":   "T2",
        "task": "Which region has the highest total sales? Show total sales per region.",
        "expected": {
            "expected_values":    ["East"],
            "expected_top_item":  "East",
            "expected_row_count": None,
            "valid_tools":        ["group_sum", "sort_by", "top_n"],
            "optimal_tool_count": 1,
        },
    },
    {
        "id":   "T3",
        "task": "Filter to only Electronics products and show the top 2 by profit.",
        "expected": {
            "expected_values":    ["Laptop Pro", "Monitor 4K"],
            "expected_top_item":  "Laptop Pro",
            "expected_row_count": 2,
            "valid_tools":        ["filter_rows", "sort_by", "top_n", "select_cols"],
            "optimal_tool_count": 3,
        },
    },
    {
        "id":   "T4",
        "task": "What is the total profit per category? Which category is most profitable?",
        "expected": {
            "expected_values":    ["Electronics"],
            "expected_top_item":  "Electronics",
            "expected_row_count": None,
            "valid_tools":        ["group_sum", "sort_by", "top_n"],
            "optimal_tool_count": 1,
        },
    },
    {
        "id":   "T5",
        "task": "Compute profit margin (profit divided by sales) for each product and show the top 3 products with the highest margin.",
        "expected": {
            "expected_values":    ["Wireless Mouse", "Keyboard", "Pen Set"],
            "expected_top_item":  None,
            "expected_row_count": 3,
            "valid_tools":        ["compute_ratio", "sort_by", "top_n", "select_cols"],
            "optimal_tool_count": 3,
        },
    },
]


# ════════════════════════════════════════════════════════════════════
# Single task runner
# ════════════════════════════════════════════════════════════════════

def run_task(graph, df: pd.DataFrame, task_def: dict) -> dict:
    initial_state = {
        "task":            task_def["task"],
        "original_df":     df.copy(),
        "current_df":      df.copy(),
        "tool_call_log":   [],
        "messages":        [],
        "pending_tool":    None,
        "pending_args":    None,
        "final_answer":    None,
        "final_df":        None,
        "retry_count":     0,
        "error_message":   None,
        "score":           None,
    }
    trace_buffer = io.StringIO()
    with contextlib.redirect_stdout(trace_buffer), contextlib.redirect_stderr(trace_buffer):
        final_state = graph.invoke(initial_state)
    scored_state = validator_node(final_state, task_def["expected"])
    final_state.update(scored_state)
    return final_state


def display_final_answer(answer) -> str:
    if not answer:
        return "(no answer produced)"

    if isinstance(answer, dict) and "final_answer" in answer:
        return str(answer["final_answer"])

    if isinstance(answer, str):
        parsed = parse_tool_response(answer)
        if isinstance(parsed, dict) and "final_answer" in parsed:
            return parsed["final_answer"]

    return str(answer)


# ════════════════════════════════════════════════════════════════════
# Eval report printer
# ════════════════════════════════════════════════════════════════════

def print_report(results: list):
    R = "\033[0m"; B = "\033[1m"
    G = "\033[92m"; Y = "\033[93m"; RED = "\033[91m"; C = "\033[96m"
    SEP = "─" * 68

    print(f"\n{B}{'═'*68}{R}")
    print(f"{B}  CSV Wrangling Agent — Eval Report  (Ollama / local){R}")
    print(f"{B}{'═'*68}{R}\n")

    total = 0
    for task_def, state in results:
        s  = state["score"]
        sc = s["score"]
        total += sc

        col = G if sc >= 80 else (Y if sc >= 50 else RED)
        print(f"{B}[{task_def['id']}]{R} Question: {task_def['task']}")
        print(SEP)

        # Score bar
        filled = int(sc / 5)
        bar = "█" * filled + "░" * (20 - filled)
        print(f"  Score : {col}{B}{sc:5.1f}/100{R}  [{col}{bar}{R}]")

        # Signal checklist
        signals = [
            ("Correct answer",    s["correct_answer"],    f"hit rate {s['value_hit_rate']:.0%}"),
            ("Top item correct",  s["top_item_correct"],  None),
            ("Row count correct", s["row_count_correct"], None),
            ("Valid tools only",  s["used_valid_tools"],  None),
            ("No tool errors",    s["no_errors"],         f"{s['error_count']} error(s)"),
        ]
        for label, passed, detail in signals:
            icon  = f"{G}✓{R}" if passed else f"{RED}✗{R}"
            extra = f"  ({detail})" if detail else ""
            print(f"    {icon}  {label}{extra}")

        # Tool trace
        seq = s["tool_sequence"]
        eff = s["tool_efficiency"]
        ec  = G if eff >= 0.9 else (Y if eff >= 0.6 else RED)
        seq_str = f"{C}{' → '.join(seq)}{R}" if seq else "(no tools called)"
        print(f"\n  Tools  ({s['total_tool_calls']}): {seq_str}")
        print(f"  Efficiency : {ec}{eff:.0%}{R}")

        # Answer
        ans = display_final_answer(s["final_answer"])
        print(f"\n  Answer : {ans}")
        print()

    avg = total / len(results)
    ac  = G if avg >= 80 else (Y if avg >= 50 else RED)
    print(f"{'═'*68}")
    print(f"{B}  OVERALL : {ac}{avg:.1f} / 100{R}{B}  across {len(results)} tasks{R}")
    print(f"{'═'*68}\n")


# ════════════════════════════════════════════════════════════════════
# Entry point
# ════════════════════════════════════════════════════════════════════

if __name__ == "__main__":

    # ── Pre-flight check ──────────────────────────────────────────
    print("Checking Ollama server...")
    if not check_ollama_running():
        print(
            "\n[ERROR] Ollama is not running.\n"
            "Start it with:   ollama serve\n"
            f"Pull a model:    ollama pull {DEFAULT_MODEL}\n"
        )
        sys.exit(1)

    models = list_available_models()
    if not models:
        print(
            f"\n[ERROR] No models found locally.\n"
            f"Run:  ollama pull {DEFAULT_MODEL}\n"
        )
        sys.exit(1)

    if DEFAULT_MODEL not in " ".join(models):
        print(f"[WARN] Model '{DEFAULT_MODEL}' not found. Available: {models}")
        print(f"       Run:  ollama pull {DEFAULT_MODEL}")
        print(f"       Or edit DEFAULT_MODEL in nodes/ollama_llm.py\n")

    print(f"Ollama running. Model: {DEFAULT_MODEL}")
    print(f"Available models: {models}\n")

    # ── Load data ─────────────────────────────────────────────────
    csv_path = os.path.join(os.path.dirname(__file__), "..", "data", "sales.csv")
    df = pd.read_csv(csv_path)
    print(f"Dataset: {len(df)} rows × {len(df.columns)} cols — {list(df.columns)}\n")

    # ── Run eval ──────────────────────────────────────────────────
    graph   = build_graph()
    results = []

    for task_def in TASKS:
        print(f"  [{task_def['id']}] Question: {task_def['task']}")
        try:
            state = run_task(graph, df, task_def)
            sc    = state["score"]["score"]
            seq   = state["score"]["tool_sequence"]
            print(f"       Final answer: {display_final_answer(state.get('final_answer'))}")
            print(f"       Score: {sc:.1f}  |  Tools: {' → '.join(seq) or 'none'}\n")
        except Exception as e:
            print(f"       [ERROR] {e}\n")
            # Build empty state so report still shows this task
            state = {
                "score": {
                    "task": task_def["task"], "score": 0.0,
                    "correct_answer": False, "top_item_correct": False,
                    "row_count_correct": False, "used_valid_tools": False,
                    "no_errors": False, "tool_efficiency": 0.0,
                    "total_tool_calls": 0, "error_count": 1,
                    "tool_sequence": [], "final_answer": f"[error: {e}]",
                    "final_df_rows": 0, "value_hit_rate": 0.0,
                }
            }
        results.append((task_def, state))

    print_report(results)
