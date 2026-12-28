"""Operator commands for the agent desk and strategy lab.

Usage: python -m app.commands.multi_agent desk | propose [ideas] | approve <id> | reject <id>
`desk` and `propose` must run in the agents worker, which has the Claude CLI; the next ticks test proposed ideas.
"""
from __future__ import annotations

import sys
import time


def main(args: list[str]) -> None:
    from app.services.multi_agent import common, desk, lab

    if args == ["desk"]:
        uid = common.user_id()
        common.heartbeat(uid, desk.CASH)
        with common.single("desk", uid) as held:
            if not held:
                sys.exit("The desk is busy; try again when its current round is over.")
            return desk.run_round(uid, int(time.time()))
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
