"""Reception and availability process report agent."""
from Helpers.langgraph_agents import generate_report


def run(context, client=None):
    return generate_report("Availability and receptionist activity agent", "availability_activity_report.txt", context, client)
