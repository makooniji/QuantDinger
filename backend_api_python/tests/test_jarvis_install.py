"""integrations/jarvis/jarvis.sh install, run in a temporary folder with stand-ins for every outside command."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "integrations/jarvis/jarvis.sh"
# `node aos.mjs <command>` logs the command; `status` answers with the given phase, and `stop` can be refused.
NODE = """#!/bin/bash
[ "$1" = aos.mjs ] || exit 0
echo "$2" >> "$LOG"
case "$2" in
  status) echo "$STATUS" ;;
  stop) exit "$STOP" ;;
esac
"""


def install(tmp_path, env_text, phase=None, stop=0):
    here = tmp_path / "repo/integrations/jarvis"
    vault, bin_ = tmp_path / "my & vault", tmp_path / "bin"
    for folder in (here, vault, bin_, tmp_path / "aos"):
        folder.mkdir(parents=True)
    shutil.copy(SCRIPT, here)
    for name in ("git", "npm", "docker", "claude"):
        (bin_ / name).write_text("#!/bin/bash\n")
    (bin_ / "node").write_text(NODE)
    for tool in bin_.iterdir():
        tool.chmod(0o755)
    env = tmp_path / "repo/.env"
    env.write_text(env_text.replace("{vault}", str(vault)))
    env.chmod(0o600)
    os.utime(env, (1, 1))
    before = env.stat()
    status = {"bridge": None, "supervisor": {"services": [{"id": "jarvis", "phase": phase}]} if phase else None}
    result = subprocess.run(["bash", str(here / "jarvis.sh"), "install", str(vault)], capture_output=True, text=True, env={
        "PATH": f"{bin_}:{os.environ['PATH']}", "HOME": str(tmp_path), "AOS_DIR": str(tmp_path / "aos"), "TMPDIR": str(tmp_path),
        "LOG": str(tmp_path / "log"), "STATUS": json.dumps(status), "STOP": str(stop)})
    after = env.stat()
    assert (after.st_ino, after.st_mode) == (before.st_ino, before.st_mode), "containers mount this very file"
    return result, env.read_text(), after.st_mtime == 1, str(vault), (tmp_path / "log").read_text().split()


def test_an_unchanged_env_is_not_written(tmp_path):
    result, env, untouched, vault, _ = install(tmp_path, "A=1\nJARVIS_VAULT={vault}\nB=2\n")
    assert result.returncode == 0, result.stderr
    assert untouched and env == f"A=1\nJARVIS_VAULT={vault}\nB=2\n"


@pytest.mark.parametrize("old, new", [("A=1\nJARVIS_VAULT=/old\nB=2\n", "A=1\nJARVIS_VAULT={vault}\nB=2\n"), ("A=1\n", "A=1\n\nJARVIS_VAULT={vault}\n")])
def test_a_changed_env_is_written_in_place(tmp_path, old, new):
    result, env, untouched, vault, _ = install(tmp_path, old)
    assert result.returncode == 0, result.stderr
    assert not untouched and env == new.replace("{vault}", vault)


@pytest.mark.parametrize("phase, commands", [(None, ["status", "setup"]), ("offline", ["status", "setup"]), ("online", ["status", "setup", "stop", "start"])])
def test_only_a_running_hud_is_restarted_after_the_build(tmp_path, phase, commands):
    result, *_, log = install(tmp_path, "A=1\n", phase)
    assert result.returncode == 0 and log == commands, result.stderr


def test_a_hud_with_an_open_task_is_left_running(tmp_path):
    result, *_, log = install(tmp_path, "A=1\n", "online", stop=1)
    assert result.returncode == 1 and "start" not in log and "old HUD still runs" in result.stderr
