"""Shared LangGraph report-agent construction and JSON handling."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from Backend.service import ServiceError
from LLMs.ollama_ai import OllamaClient


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROMPTS_ROOT = PROJECT_ROOT / "prompts"


class ReportState(TypedDict, total=False):
    context: dict[str, Any]
    instructions: str
    report: dict[str, Any]


def build_report_graph(agent_name: str, prompt_filename: str,
                       client: OllamaClient | None = None):
    """Build a two-step LangGraph that loads a process prompt and drafts JSON."""
    ollama = client or OllamaClient()
    prompt_path = PROMPTS_ROOT / prompt_filename

    def prepare(_: ReportState) -> dict[str, str]:
        try:
            instructions = prompt_path.read_text(encoding="utf-8")
        except OSError as error:
            raise ServiceError(f"The {agent_name} prompt could not be loaded.", 500) from error
        if len(instructions) > 12000:
            raise ServiceError(f"The {agent_name} prompt is too large.", 500)
        return {"instructions": instructions}

    def draft(state: ReportState) -> dict[str, Any]:
        context = state.get("context")
        if not isinstance(context, dict):
            raise ServiceError("Report context is invalid.", 500)
        raw = ollama.generate(
            "You are the " + agent_name + ". Use only the supplied records. Do not infer, diagnose, prescribe, or add facts. Return exactly one JSON object following the instructions.",
            state["instructions"] + "\n\nRecord data:\n" + json.dumps(context, ensure_ascii=False),
            json_output=True,
        )
        try:
            report = json.loads(raw)
        except json.JSONDecodeError as error:
            raise ServiceError("The agent returned invalid JSON. Please generate the report again.", 502) from error
        if not isinstance(report, dict):
            raise ServiceError("The agent returned an invalid report structure. Please try again.", 502)
        return {"report": report}

    graph = StateGraph(ReportState)
    graph.add_node("prepare_prompt", prepare)
    graph.add_node("draft_report", draft)
    graph.add_edge(START, "prepare_prompt")
    graph.add_edge("prepare_prompt", "draft_report")
    graph.add_edge("draft_report", END)
    return graph.compile()


def generate_report(agent_name: str, prompt_filename: str,
                    context: dict[str, Any], client: OllamaClient | None = None) -> dict[str, Any]:
    result = build_report_graph(agent_name, prompt_filename, client).invoke({"context": context})
    report = result.get("report")
    if not isinstance(report, dict):
        raise ServiceError("The agent did not produce a report. Please try again.", 502)
    return report
