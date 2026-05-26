# CSV Analytics Agent Evaluator

This project is an offline evaluation harness for a CSV-analysis agent. The agent reads a pandas DataFrame, chooses from a small local toolset, asks a local Ollama model what to do next, and keeps looping until it can return a final answer. Everything runs on your machine. No API keys are required.

## What this project is for

The goal is to test whether an LLM can solve common spreadsheet-style tasks using structured tool calls instead of free-form guessing. The tasks in this repo are things like:

- finding the top N rows by sales or profit
- filtering rows by category or region
- aggregating totals by group
- computing derived columns such as profit margin
- returning a clean final answer that can be scored automatically

The evaluator measures both correctness and tool usage, so the project is useful for benchmarking local agents, debugging prompts, and comparing models.

## How the system works

The runtime is a simple loop:

1. `eval_harness.py` loads `sales.csv` and defines the task list.
2. `graph.py` builds the LangGraph state machine.
3. `graph_nodes.py` sends the task plus DataFrame context to Ollama.
4. The model returns JSON that either requests a tool or provides a final answer.
5. `tool_node` runs the selected pandas tool from `dataframe_tools.py`.
6. The result preview is sent back to the model.
7. `validator_node` scores the final answer against the expected output.
8. The harness prints a report with the score, answer, and tool sequence.

The important design choice is that the agent never edits files or reaches outside the local process. All transformations happen in memory on the DataFrame.

## Architecture

```mermaid
flowchart TD
    A[Task from eval_harness.py] --> B[agent_node]
    B --> C[Local Ollama model]
    C -->|JSON tool call| D[tool_node]
    D --> E[Updated DataFrame + preview]
    E --> B
    C -->|final_answer JSON| F[validator_node]
    F --> G[Score + report]
```

### Core pieces

- `eval_harness.py` is the entry point for evaluation runs.
- `graph.py` defines the control flow between agent and tool execution.
- `graph_nodes.py` contains the runtime behavior for the agent, tool runner, and validator.
- `dataframe_tools.py` contains the only operations the model is allowed to use.
- `ollama_llm.py` handles the local HTTP call to Ollama and parses the JSON reply.
- `state.py` defines the shared state object passed between graph nodes.
- `agent_memory.py` records recent runs so the prompt can include lightweight memory.

## Why JSON tool calling is used

The model is instructed to return a single JSON object like:

```json
{"tool": "sort_by", "args": {"col": "sales", "ascending": false}, "reason": "Rank products by sales first."}
```

or:

```json
{"final_answer": "Laptop Pro is the top-selling product.", "reason": "The result is already ranked and complete."}
```

This is more stable than asking the model to write natural language because the evaluator can parse the result, retry failed tool calls, and score the output consistently.

## Project output

When you run the harness, it prints three layers of output:

- the raw LLM request and response for debugging
- the tool execution trace, including any errors or retries
- the final evaluation report with a score per task

The report shows:

- the final answer returned by the agent
- the sequence of tools used
- whether the answer matched the expected values
- whether the row count and top item were correct
- whether the tool usage stayed valid and efficient

## Tool reference

These are the only tools the agent can call. They are all pure pandas operations.

| Tool | Purpose | Typical use |
|------|---------|-------------|
| `filter_rows(df, col, val)` | Keep only matching rows | Tasks that say filter, only, or where |
| `sort_by(df, col, ascending=False)` | Sort the DataFrame by a column | Top, highest, lowest, rank |
| `group_sum(df, group_col, sum_col)` | Aggregate totals by group | Per category, per region, total by group |
| `top_n(df, n)` | Return the first N rows | Top 3, top 5, first 2 |
| `select_cols(df, cols)` | Keep only selected columns | Clean up output before final answer |
| `compute_ratio(df, numerator_col, denominator_col, result_col)` | Add a derived ratio column | Margin, rate, percent, per-unit calculations |

### Tool behavior details

- `filter_rows` matches values case-insensitively for text columns and also supports numeric comparison when possible.
- `sort_by` defaults to descending order, which matches most ranking tasks.
- `group_sum` produces grouped totals and sorts them highest-first.
- `top_n` is usually used after `sort_by` or `group_sum`.
- `select_cols` is useful when the agent has the right data but needs a cleaner final table.
- `compute_ratio` creates a new column and safely handles divide-by-zero cases.

## Scoring

Each task is scored on a 0 to 100 scale.

| Signal | Weight | What it checks |
|--------|--------|----------------|
| Correct answer | 40% | Expected values appear in the final answer or result |
| Top item correct | 20% | The first item matches the expected winner |
| Row count correct | 15% | The returned table has the expected number of rows |
| Valid tools only | 10% | No hallucinated or unsupported tool calls |
| No errors | 10% | The run completed without tool failures |
| Tool efficiency | 5% | Fewer unnecessary tool calls score better |

## Files and roles

| File | Role |
|------|------|
| `eval_harness.py` | Loads data, runs tasks, prints the report |
| `graph.py` | Builds the LangGraph workflow |
| `graph_nodes.py` | Agent, tool, and validator node logic |
| `dataframe_tools.py` | Local pandas tools and tool registry |
| `ollama_llm.py` | Ollama HTTP client and JSON parsing |
| `state.py` | Shared TypedDict state definition |
| `agent_memory.py` | Stores short run history for prompt context |
| `sales.csv` | Small sample dataset used for evaluation |

## Running the project

### 1. Install Ollama

Download and install Ollama from:

https://ollama.com/download

Then start the server:

```powershell
ollama serve
```

### 2. Pull a model

Pick one local model:

```powershell
ollama pull llama3.2
ollama pull mistral
ollama pull qwen2.5
ollama pull llama3.1
```

`llama3.2` is usually the best default for fast tool use.

### 3. Install Python dependencies

```powershell
& .\.venv\Scripts\Activate.ps1
pip install langgraph langchain-core langchain-ollama ollama pandas
```

### 4. Run the evaluator

```powershell
& .\.venv\Scripts\python.exe eval_harness.py
```

## Example task flow

For a task like “What are the top 3 products by sales?” the agent usually:

1. sorts by the sales column
2. takes the top 3 rows
3. optionally selects the useful columns for display
4. returns a final answer describing the ranking

For a task like “What is the total profit per category?” the agent usually:

1. groups rows by category
2. sums the profit column
3. sorts the totals
4. returns the winning category and the aggregated table

## Customization

### Change the model

Edit `DEFAULT_MODEL` in `ollama_llm.py`.

### Add a new tool

1. Implement the pandas function in `dataframe_tools.py`.
2. Register it in `TOOL_REGISTRY`.
3. Document it in `TOOL_DOCS` so the model can see the exact JSON format.

### Add a new evaluation task

Add another item to the `TASKS` list in `eval_harness.py` with:

- the natural-language task
- the expected values
- the expected top item
- the expected row count
- the valid tools list
- the optimal tool count

## Notes on output quality

If the agent finds the right answer but the output looks messy, the weak point is usually not the data operation itself. It is often the final formatting step. In that case, `select_cols` is the tool that makes the result easier to read without changing the underlying analysis.

If a tool call fails, the error is fed back into the message history so the model can retry with corrected arguments.

## Quick summary

This project is a fully local CSV analytics agent benchmark. It combines LangGraph, pandas, and Ollama to test whether a model can choose the right data tools, use them in the right order, and return a correct final answer that can be scored automatically.

If you want, I can also add a short project diagram or a contributor section that explains how to extend the toolset and evaluation tasks.
```
