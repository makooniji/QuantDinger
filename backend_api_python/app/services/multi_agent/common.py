"""Database access, single-flight locking and the Claude call shared by the desk and the lab."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
import zlib
from contextlib import contextmanager

from app.utils.db import get_db_connection


def user_id() -> int:
    return int(os.getenv("MULTI_AGENT_USER_ID", "1"))


def claude_ready() -> bool:
    return bool(os.getenv("CLAUDE_CODE_OAUTH_TOKEN", "").strip())


@contextmanager
def cursor():
    """One transaction: committed on success, rolled back on error."""
    with get_db_connection() as db:
        cur = db.cursor()
        try:
            yield cur
            db.commit()
        finally:
            cur.close()


def rows(sql, *args):
    with cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchall()


def insert(sql, *args):
    """Insert one row and return its id."""
    with cursor() as cur:
        cur.execute(sql, args)
        return cur.lastrowid


def run(sql, *args):
    with cursor() as cur:
        cur.execute(sql, args)


@contextmanager
def single(name, uid):
    """Yields False when another worker holds the job. PostgreSQL frees the lock if this worker dies."""
    key = (zlib.crc32(f"multi-agent:{name}".encode()) & 0x7FFFFFFF, uid)
    with get_db_connection() as db:
        cur = db.cursor()
        cur.execute("SELECT pg_try_advisory_lock(%s, %s) AS ok", key)
        held = cur.fetchone()["ok"]
        db.commit()  # the lock belongs to the session, so no transaction stays open during a long job
        try:
            yield held
        finally:
            if held:
                cur.execute("SELECT pg_advisory_unlock(%s, %s)", key)
                db.commit()
            cur.close()


def heartbeat(uid, cash):
    """Create the paper account on first use and record that the worker is alive."""
    run("""INSERT INTO qd_agent_desk_accounts (user_id, cash, peak, worker_seen_at, claude_ready) VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (user_id) DO UPDATE SET worker_seen_at = EXCLUDED.worker_seen_at, claude_ready = EXCLUDED.claude_ready
           RETURNING user_id""", uid, cash, cash, int(time.time()), claude_ready())


def claude(system, fields, material, model, timeout=240):
    """One call with no tools, settings, session or platform secrets, so hostile text in the material has nothing to act on."""
    schema = {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}
    result = subprocess.run(
        ["claude", "-p", "--safe-mode", "--tools", "", "--model", model, "--no-session-persistence", "--output-format", "json",
         "--system-prompt", system, "--json-schema", json.dumps(schema)],
        input=f"<data>\n{json.dumps(material, ensure_ascii=False, default=str)}\n</data>", capture_output=True, text=True,
        timeout=timeout, cwd=tempfile.gettempdir(),
        env={k: os.environ[k] for k in ("PATH", "HOME", "CLAUDE_CODE_OAUTH_TOKEN", "HTTPS_PROXY", "NO_PROXY") if k in os.environ})
    try:
        reply = json.loads(result.stdout or "{}")
    except ValueError:
        reply = {}
    answer = reply.get("structured_output")
    if result.returncode or reply.get("is_error") or not isinstance(answer, dict) or not set(fields) <= set(answer):
        raise RuntimeError(f"Claude gave no usable answer: {str(reply.get('result') or result.stderr)[:200]}")
    return answer, float(reply.get("total_cost_usd") or 0)
