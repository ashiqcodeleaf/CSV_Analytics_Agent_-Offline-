"""
tools/dataframe_tools.py
─────────────────────────
Pure local pandas tool functions.
Zero network calls. Zero API keys.

Each function:
  - Takes the current DataFrame + typed parameters
  - Returns (new_DataFrame, log_string)
  - Raises ValueError on bad input so agent can retry
"""

import pandas as pd
from typing import Tuple, List


# ════════════════════════════════════════════
# Tool functions
# ════════════════════════════════════════════

def filter_rows(df: pd.DataFrame, col: str, val: str) -> Tuple[pd.DataFrame, str]:
    """Keep rows where df[col] == val (case-insensitive)."""
    if col not in df.columns:
        raise ValueError(f"Column '{col}' not in DataFrame. Available: {list(df.columns)}")
    try:
        result = df[df[col] == float(val)].copy()
    except ValueError:
        result = df[df[col].astype(str).str.strip().str.lower() == val.strip().lower()].copy()
    if result.empty:
        raise ValueError(f"No rows found where '{col}' == '{val}'")
    return result.reset_index(drop=True), f"filter_rows('{col}', '{val}') → {len(result)} rows"


def sort_by(df: pd.DataFrame, col: str, ascending: bool = False) -> Tuple[pd.DataFrame, str]:
    """Sort DataFrame by column. Default: descending."""
    if col not in df.columns:
        raise ValueError(f"Column '{col}' not in DataFrame. Available: {list(df.columns)}")
    result = df.sort_values(by=col, ascending=ascending).reset_index(drop=True)
    direction = "asc" if ascending else "desc"
    return result, f"sort_by('{col}', {direction}) → {len(result)} rows"


def group_sum(df: pd.DataFrame, group_col: str, sum_col: str) -> Tuple[pd.DataFrame, str]:
    """Group by group_col, sum sum_col. Returns aggregated DataFrame sorted by total desc."""
    for c in [group_col, sum_col]:
        if c not in df.columns:
            raise ValueError(f"Column '{c}' not in DataFrame. Available: {list(df.columns)}")
    result = (
        df.groupby(group_col)[sum_col]
        .sum()
        .reset_index()
        .rename(columns={sum_col: f"total_{sum_col}"})
        .sort_values(f"total_{sum_col}", ascending=False)
        .reset_index(drop=True)
    )
    return result, f"group_sum('{group_col}', '{sum_col}') → {len(result)} groups"


def top_n(df: pd.DataFrame, n: int) -> Tuple[pd.DataFrame, str]:
    """Return first N rows (call after sort_by or group_sum)."""
    if n <= 0:
        raise ValueError(f"n must be > 0, got {n}")
    result = df.head(n).copy()
    return result, f"top_n({n}) → {len(result)} rows"


def select_cols(df: pd.DataFrame, cols: List[str]) -> Tuple[pd.DataFrame, str]:
    """Keep only specified columns."""
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise ValueError(f"Columns not found: {missing}. Available: {list(df.columns)}")
    return df[cols].copy(), f"select_cols({cols})"


def compute_ratio(df: pd.DataFrame, numerator_col: str, denominator_col: str, result_col: str) -> Tuple[pd.DataFrame, str]:
    """Add a new column = numerator / denominator (safe division)."""
    for c in [numerator_col, denominator_col]:
        if c not in df.columns:
            raise ValueError(f"Column '{c}' not in DataFrame. Available: {list(df.columns)}")
    result = df.copy()
    result[result_col] = result.apply(
        lambda r: round(r[numerator_col] / r[denominator_col], 4)
        if r[denominator_col] != 0 else None,
        axis=1,
    )
    return result, f"compute_ratio('{numerator_col}'/'{denominator_col}') → new col '{result_col}'"


# ════════════════════════════════════════════
# Registry — maps tool name string → function
# ════════════════════════════════════════════

TOOL_REGISTRY = {
    "filter_rows":   filter_rows,
    "sort_by":       sort_by,
    "group_sum":     group_sum,
    "top_n":         top_n,
    "select_cols":   select_cols,
    "compute_ratio": compute_ratio,
}

# Human-readable tool docs (shown in the LLM system prompt)
TOOL_DOCS = """
Available tools (call ONE at a time using exact JSON format):

1. filter_rows(col, val)
   - Keep only rows where column equals value
   - Example: {"tool": "filter_rows", "args": {"col": "category", "val": "Electronics"}}

2. sort_by(col, ascending=false)
   - Sort DataFrame by column (default descending)
   - Example: {"tool": "sort_by", "args": {"col": "sales", "ascending": false}}

3. group_sum(group_col, sum_col)
   - Group by one column and sum another
   - Example: {"tool": "group_sum", "args": {"group_col": "region", "sum_col": "sales"}}

4. top_n(n)
   - Return first N rows (use after sort_by or group_sum)
   - Example: {"tool": "top_n", "args": {"n": 3}}

5. select_cols(cols)
   - Keep only specified columns
   - Example: {"tool": "select_cols", "args": {"cols": ["product", "sales"]}}

6. compute_ratio(numerator_col, denominator_col, result_col)
   - Add new column = numerator / denominator
   - Example: {"tool": "compute_ratio", "args": {"numerator_col": "profit", "denominator_col": "sales", "result_col": "margin"}}
"""
