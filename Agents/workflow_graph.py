"""LangGraph representation of the end-to-end clinic visit workflow."""
from typing import TypedDict

from langgraph.graph import END, START, StateGraph


class WorkflowState(TypedDict, total=False):
    appointment_id: int


def _process_step(state: WorkflowState) -> WorkflowState:
    return state


def build_workflow_graph():
    graph = StateGraph(WorkflowState)
    for node in ("availability", "triage", "clinician_visit", "plan_followup", "checkout"):
        graph.add_node(node, _process_step)
    graph.add_edge(START, "availability")
    graph.add_edge("availability", "triage")
    graph.add_edge("triage", "clinician_visit")
    graph.add_edge("clinician_visit", "plan_followup")
    graph.add_edge("plan_followup", "checkout")
    graph.add_edge("checkout", END)
    return graph.compile()
