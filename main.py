"""Start the AgentLab terminal interface."""

import argparse

from interface.app import AgentLabApp
from runtime.loader import check_agents


if __name__ == "__main__":
	parser = argparse.ArgumentParser(description="Start the AgentLab terminal interface.")
	parser.add_argument(
		"agent",
		nargs="?",
		default=None,
		help="agent folder to start with (default: preferred or first discovered)",
	)
	parser.add_argument(
		"--check",
		action="store_true",
		help="print one-line setup information for each discovered agent",
	)
	arguments = parser.parse_args()
	if arguments.check:
		for status_line in check_agents():
			print(status_line)
	else:
		AgentLabApp(initial_agent=arguments.agent).run()
