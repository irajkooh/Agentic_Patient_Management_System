"""Checkout process report agent."""
from Helpers.langgraph_agents import generate_report


def run(context, client=None):
    return generate_report("Checkout agent", "checkout_report.txt", context, client)
