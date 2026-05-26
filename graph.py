"""
graph.py
─────────
Builds the LangGraph state machine.

Flow:
                ┌───────────┐
                │   START   │
                └─────┬─────┘
                      │
               ┌──────▼──────┐
         ┌────►│  agent_node │◄──────────────────┐
         │     └──────┬──────┘                   │
         │            │                          │
         │   ┌────────▼──────────┐               │
         │   │  pending tool?    │               │
         │   └──┬────────────┬───┘               │
         │      │ yes        │ no                 │
         │  ┌───▼────┐   ┌───▼───┐               │
         │  │tool_   │   │  END  │               │
         │  │ node   │   └───────┘               │
         │  └───┬────┘                           │
         │      │                                │
         │  ┌───▼──────────────┐                 │
         │  │ retry limit hit? │                 │
         │  └──┬───────────┬───┘                 │
         │     │ no        │ yes                  │
         │     └───────────┘─────────────────────┘
         │             loop
         └── (agent loops until done or retry exceeded)
"""

import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from langgraph.graph import StateGraph, END
from state import AgentState
from graph_nodes import agent_node, tool_node, MAX_RETRIES


# ── Routing functions ─────────────────────────────────────────────

def route_after_agent(state: AgentState) -> str:
    """After agent_node: go execute the tool, or finish."""
    if state.get("pending_tool"):
        return "tool_node"
    return END


def route_after_tool(state: AgentState) -> str:
    """After tool_node: loop back to agent, unless max retries exceeded."""
    if state.get("retry_count", 0) >= MAX_RETRIES:
        return END   # Validator will score this as incomplete
    return "agent_node"


# ── Graph assembly ────────────────────────────────────────────────

def build_graph():
    graph = StateGraph(AgentState)

    graph.add_node("agent_node", agent_node)
    graph.add_node("tool_node",  tool_node)

    graph.set_entry_point("agent_node")

    graph.add_conditional_edges(
        "agent_node",
        route_after_agent,
        {"tool_node": "tool_node", END: END},
    )

    graph.add_conditional_edges(
        "tool_node",
        route_after_tool,
        {"agent_node": "agent_node", END: END},
    )

    return graph.compile()
