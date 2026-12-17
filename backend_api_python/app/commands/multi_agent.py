"""Operator commands for the agent desk and strategy lab.

Usage: python -m app.commands.multi_agent propose [ideas] | approve <id> | reject <id>
`propose` must run in the agents worker, which has the Claude CLI; the next ticks test the ideas.
"""
from __future__ import annotations

import sys


def main(args: list[str]) -> None:
    from app.services.multi_agent import common, lab

    if args[:1] == ["propose"] and len(args) <= 2:
        with common.single("lab", common.user_id()) as held:
            if not held:
                sys.exit("The lab is busy; try again when its current test is over.")
            return lab.propose(common.user_id(), int(args[1]) if len(args) == 2 else lab.BATCH)
    if args[:1] in (["approve"], ["reject"]) and len(args) == 2:
        stage = lab.decide(common.user_id(), int(args[1]), args[0] == "approve")
        return print(stage) if stage else sys.exit(f"#{args[1]} is not waiting for a decision.")
    sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
