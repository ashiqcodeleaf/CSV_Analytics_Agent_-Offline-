# Architecture Overview — CSV Wrangling Agent Evaluator

This document explains how the project works and how each Python file contributes to the evaluation pipeline.

## Pipeline Summary (high level)

Load dataset → build graph → run agent loop → execute tools → validate → report

- Load dataset: `eval_harness.py` reads `data/sales.csv` and defines `TASKS`.
- Build graph: `graph.py` assembles the state-machine (agent_node ↔ tool_node) and returns a compiled graph.
- Agent turn (`agent_node` in `graph_nodes.py`): sends conversation (system prompt + history + task) to the local LLM client (`ollama_llm.py`), expects a JSON reply describing a tool call or the final answer.
- Tool execution (`tool_node` in `graph_nodes.py`): looks up and runs a Python tool from `dataframe_tools.py` on the current pandas DataFrame, returns `(new_df, log_str)`, and feeds a result preview back to the agent.
- Loop: the graph routing (from `graph.py`) repeats agent ↔ tool until the agent returns `final_answer` or retry limit is exceeded.
- Validation: `validator_node` (in `graph_nodes.py`) scores the final answer against the ground truth supplied in each task definition.
- Report: `eval_harness.py` collects scored states and prints a per-task and overall evaluation report.

---

## Per-file explanation (purpose, role, key functions, inputs & outputs)

- **eval_harness.py**
  - Purpose: top-level runner and evaluation harness.
  - Role: loads CSV, defines the `TASKS` suite, constructs the graph, runs each task, and prints a color-coded evaluation report.
  - Key functions:
    - `TASKS`: list of task dicts with `task` and `expected` ground-truth data.
    - `run_task(graph, df, task_def)`: builds initial `AgentState`, invokes the graph, runs validator, returns final state.
    - `print_report(results)`: prints per-task scores, tool traces, and final answers.
  - Inputs: `data/sales.csv`, compiled graph from `graph.py`.
  - Outputs: terminal logs and the final evaluation report.
  - File: [eval_harness.py](eval_harness.py)

- **graph.py**
  - Purpose: assemble and compile the LangGraph state machine.
  - Role: add nodes (`agent_node`, `tool_node`), set entrypoint, and add conditional routing edges.
  - Key functions: `route_after_agent(state)`, `route_after_tool(state)`, `build_graph()`.
  - Inputs/Outputs: depends on `AgentState` (from `state.py`) and returns a compiled graph used by the harness.
  - File: [graph.py](graph.py)

- **graph_nodes.py**
  - Purpose: node implementations and the system prompt builder.
  - Role & key functions:
    - `build_system_prompt(df)`: builds the system prompt containing DATAFRAME info and `TOOL_DOCS`.
    - `agent_node(state)`: calls `ollama_llm.call_ollama(messages, model)`, logs the raw response, uses `parse_tool_response`, synthesizes a readable `reason` when model omits one, and sets `pending_tool` or `final_answer`.
    - `tool_node(state)`: executes tools from `TOOL_REGISTRY` (in `dataframe_tools.py`), appends tool result messages, logs `tool_call_log`, and provides a DataFrame preview back to the agent.
    - `validator_node(state, expected)`: scores `final_answer` and `final_df` against `expected` signals and returns a `score` dict.
  - Inputs: `AgentState` dict; uses helpers from `ollama_llm` and tools registry.
  - Outputs: updated `state` for the graph to continue or finish.
  - File: [graph_nodes.py](graph_nodes.py)

- **dataframe_tools.py**
  - Purpose: local pandas-based tool implementations.
  - Role: each tool is pure Python (pandas) and returns `(new_df, log_str)`; `TOOL_REGISTRY` maps string names to functions; `TOOL_DOCS` describes usage for the system prompt.
  - Tools provided: `filter_rows`, `sort_by`, `group_sum`, `top_n`, `select_cols`, `compute_ratio`.
  - Inputs: current DataFrame and arguments for the tool.
  - Outputs: new DataFrame and a log string describing the operation.
  - File: [dataframe_tools.py](dataframe_tools.py)

- **ollama_llm.py**
  - Purpose: thin client for the local Ollama server and robust JSON parsing for model replies.
  - Role:
    - `check_ollama_running()` / `list_available_models()` — preflight checks.
    - `call_ollama(messages, model, temperature)` — POST to `http://localhost:11434/api/chat`, returns raw content string.
    - `parse_tool_response(raw)` — extracts a JSON block or treats the text as final answer. Handles fences and common quirks.
  - Inputs: conversation messages and model name.
  - Outputs: raw string reply; `parse_tool_response` returns a dict with `tool` or `final_answer`.
  - File: [ollama_llm.py](ollama_llm.py)

- **state.py**
  - Purpose: typed `AgentState` definition used by the graph and nodes.
  - Role: defines keys present in the state dict flowing between nodes: task, original_df, current_df, tool_call_log, messages, pending_tool, final_answer, retry_count, error_message, score, etc.
  - File: [state.py](state.py)

- **sales.csv**
  - Purpose: sample dataset (15 rows) used by the TASKS in the harness. Column names are exposed to the agent in the system prompt (case-sensitive).
  - File: `data/sales.csv`

---

## Runtime behavior and common failure modes

- The agent must return a single JSON object per reply. `parse_tool_response` extracts the JSON block. If parsing fails, the full reply is treated as a `final_answer`.
- If the model calls a tool with incorrect args, the tool function raises (ValueError/TypeError), `tool_node` captures the error and appends it to `messages` so the agent can recover and try again.
- Preflight: `eval_harness.py` checks `ollama_llm.check_ollama_running()` and available models; the harness exits with an explanatory message if the local service is not reachable.

## How to extend or modify

- Add a tool: implement a function in `dataframe_tools.py`, add it to `TOOL_REGISTRY`, and document it in `TOOL_DOCS` (example JSON usage). The system prompt includes `TOOL_DOCS` so the model sees the exact call shape.
- Add a task: append an entry to the `TASKS` list inside `eval_harness.py` with `task` and `expected` ground truth.
- Change model: edit `DEFAULT_MODEL` in `ollama_llm.py` or pass a different model through code.
- Adjust previews: `graph_nodes.tool_node` currently prints full previews; change `preview = result_df.to_string(index=False)` to `result_df.head(N).to_string(...)` or I can add a `PREVIEW_ROWS` setting.

## Quick run (PowerShell)

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
& .\.venv\Scripts\Activate.ps1
& .\.venv\Scripts\python.exe -m py_compile graph_nodes.py eval_harness.py
& .\.venv\Scripts\python.exe eval_harness.py
```

Ensure Ollama is running before the harness:

```powershell
ollama serve
# (in a separate terminal) ollama pull llama3.2
```

---

If you want, I can:
- Add a `PREVIEW_ROWS` config to `graph_nodes.py` (quick patch),
- Add a developer `CONTRIBUTING.md` showing how to add tools and tasks, or
- Produce a one-page diagram image of the flow.

Which would you like next?
