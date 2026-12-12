"""Medical Assistant Triage process report agent."""
from Helpers.langgraph_agents import generate_report


def run(context, client=None):
    return generate_report("Triage agent", "triage_report.txt", context, client)
