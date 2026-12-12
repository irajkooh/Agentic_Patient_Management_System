"""Clinician diagnosis and medication process report agent."""
from Helpers.langgraph_agents import generate_report


def run(context, client=None):
    return generate_report("Clinician visit agent", "clinician_visit_report.txt", context, client)
