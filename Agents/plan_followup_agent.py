"""Plan and follow-up process report agent."""
from Helpers.langgraph_agents import generate_report


def run(context, client=None):
    return generate_report("Plan and follow-up agent", "plan_followup_report.txt", context, client)
