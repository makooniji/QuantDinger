"""Database access, single-flight locking, and AI calls shared by the desk, lab, and signals."""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import tempfile
import threading
import time
import zlib
from contextlib import contextmanager

from app.utils.db import get_db_connection
from app.utils.logger import get_logger
from app.utils.model_text import json_object_text, strip_code_fence
from app.utils.redaction import redact_secrets

logger = get_logger(__name__)

LLM_MODES = frozenset({"auto", "llm_only", "claude_only"})
_LLM_ENV_EXACT_KEYS = frozenset({
    "MULTI_AGENT_LLM_MODE",
    "MULTI_AGENT_DESK_HOURS_BJ",
    "MULTI_AGENT_LAB_ENABLED",
    "CLAUDE_CODE_OAUTH_TOKEN",
    "LLM_PROVIDER",
    "LLM_MAX_TOKENS",
    "LLM_PROXY_URL",
    "LLM_USE_SYSTEM_PROXY",
    "AI_CODE_GEN_MODEL",
    "BILLING_ENABLED",
})
_LLM_ENV_PROVIDERS = (
    "OPENROUTER",
    "OPENAI",
    "GOOGLE",
    "DEEPSEEK",
    "GROK",
    "ATLASCLOUD",
    "CUSTOM",
    "MINIMAX",
    "LITELLM",
)
_LLM_ENV_PROVIDER_KEYS = frozenset(
    f"{provider}_{suffix}"
    for provider in _LLM_ENV_PROVIDERS
    for suffix in ("API_KEY", "BASE_URL", "API_URL", "MODEL", "TIMEOUT")
)
_KEY_ENV_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]*_API_KEY$")
_RAW_SECRET_PATTERN = re.compile(
    r"\b(?:sk-[A-Za-z0-9._-]{8,}|AIza[A-Za-z0-9_-]{16,}|xai-[A-Za-z0-9._-]{8,})\b"
)

_env_sync_lock = threading.Lock()
_env_file_stamp: tuple[str, int, int] | None = None
_env_file_snapshot: dict[str, str] = {}


def user_id() -> int:
    return int(os.getenv("MULTI_AGENT_USER_ID", "1"))


def sanitize_error(text, secrets=()) -> str:
    """Scrub credentials, bearer tokens, and active secret strings before logging or saving."""
    cleaned = redact_secrets(text)
    for secret in secrets:
        value = str(secret or "").strip()
        if len(value) >= 6:
            cleaned = cleaned.replace(value, "<redacted>")
    return _RAW_SECRET_PATTERN.sub("<redacted>", cleaned)


def _sync_runtime_llm_env(extra_keys=()) -> None:
    """Pick up edited LLM/.env settings in long-lived workers without overwriting container topology."""
    global _env_file_stamp, _env_file_snapshot
    from app.services.settings.env_file import ENV_FILE_PATH, read_env_file
    from app.utils.config_loader import clear_config_cache

    env_path = os.environ.get("QUANTDINGER_ENV_FILE") or ENV_FILE_PATH
    if not env_path or not os.path.exists(env_path):
        return
    try:
        st = os.stat(env_path)
    except OSError:
        return
    stamp = (os.path.abspath(env_path), st.st_mtime_ns, st.st_size)

    with _env_sync_lock:
        if _env_file_stamp is None:
            # Record initial file state without clobbering container env or test monkeypatches.
            _env_file_stamp = stamp
            _env_file_snapshot = read_env_file(env_path)
            return
        if stamp == _env_file_stamp:
            return
        allowed = set(_LLM_ENV_EXACT_KEYS) | set(_LLM_ENV_PROVIDER_KEYS)
        for key in extra_keys:
            if isinstance(key, str) and _KEY_ENV_PATTERN.fullmatch(key):
                allowed.add(key)
        latest = read_env_file(env_path)
        changed = False
        for key in allowed:
            new_val = latest.get(key)
            old_val = _env_file_snapshot.get(key)
            if new_val == old_val:
                continue
            if new_val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = new_val
            changed = True
        _env_file_stamp = stamp
        _env_file_snapshot = latest
        if changed:
            clear_config_cache()


def llm_mode() -> str:
    """Active multi-agent LLM routing mode: auto (default), llm_only, or claude_only."""
    _sync_runtime_llm_env()
    raw = os.getenv("MULTI_AGENT_LLM_MODE", "auto").strip().lower()
    if raw in LLM_MODES:
        return raw
    if raw:
        logger.warning("Unknown MULTI_AGENT_LLM_MODE=%r; defaulting to auto", raw)
    return "auto"


def _claude_cli_ready() -> bool:
    return bool(os.getenv("CLAUDE_CODE_OAUTH_TOKEN", "").strip())


def _llm_service_status() -> dict:
    """Inspect whether System Settings (DB catalog or .env) provides a usable LLMService channel."""
    from app.services import llm as llm_mod

    channel = None
    try:
        channel = llm_mod.selected_channel()
    except Exception as exc:
        logger.debug("Multi-agent AI catalog check skipped: %s", sanitize_error(exc))
        return {"ready": False, "provider": None, "channel": None, "model": None}

    extra_keys = (channel.get("key_env"),) if isinstance(channel, dict) and channel.get("key_env") else ()
    _sync_runtime_llm_env(extra_keys=extra_keys)

    try:
        service = llm_mod.LLMService(billing_user_id=user_id())
        provider = service.provider
        configured = service.is_configured(provider)
        model = (service.get_default_model(provider) or "").strip()
    except Exception as exc:
        logger.warning("Multi-agent LLMService check failed: %s", sanitize_error(exc))
        return {
            "ready": False,
            "provider": channel.get("provider") if isinstance(channel, dict) else None,
            "channel": channel.get("id") if isinstance(channel, dict) else None,
            "model": channel.get("default_model") if isinstance(channel, dict) else None,
        }

    return {
        "ready": bool(configured and model),
        "provider": provider.value if provider else None,
        "channel": channel.get("id") if isinstance(channel, dict) else None,
        "model": model or None,
    }


def llm_status() -> dict:
    """Sanitized AI channel readiness for heartbeats, API status, and diagnostics (no secrets)."""
    mode = llm_mode()
    claude_ok = _claude_cli_ready()
    llm_info = _llm_service_status() if mode != "claude_only" else {
        "ready": False, "provider": None, "channel": None, "model": None,
    }
    llm_ok = bool(llm_info["ready"])

    if mode == "claude_only":
        ready = claude_ok
        active = "claude" if claude_ok else "none"
        fallback = None
    elif mode == "llm_only":
        ready = llm_ok
        active = "llm" if llm_ok else "none"
        fallback = None
    else:
        ready = claude_ok or llm_ok
        active = "claude" if claude_ok else ("llm" if llm_ok else "none")
        fallback = "llm" if (claude_ok and llm_ok) else None

    return {
        "ready": ready,
        "mode": mode,
        "active_channel": active,
        "fallback_channel": fallback,
        "claude_ready": claude_ok,
        "llm_ready": llm_ok,
        "llm_provider": llm_info["provider"],
        "llm_channel": llm_info["channel"],
        "llm_model": llm_info["model"],
    }


def claude_ready() -> bool:
    """True when at least one AI channel allowed by MULTI_AGENT_LLM_MODE is ready."""
    return bool(llm_status()["ready"])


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


def _parse_json_object(raw: str) -> dict:
    """Parse a JSON object from raw LLM text, tolerating markdown code fences or surrounding prose."""
    text = str(raw or "").strip()
    if not text:
        raise ValueError("empty response")

    candidates = [text]
    stripped = strip_code_fence(text)
    if stripped and stripped != text:
        candidates.append(stripped)
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fenced:
        inner = fenced.group(1).strip()
        if inner and inner not in candidates:
            candidates.append(inner)
    for item in list(candidates):
        extracted = json_object_text(item)
        if extracted and extracted not in candidates:
            candidates.append(extracted)

    last_error = None
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except ValueError as exc:
            last_error = exc
            continue
        if isinstance(parsed, dict):
            return parsed
        raise ValueError(f"expected JSON object, got {type(parsed).__name__}")
    raise ValueError(f"invalid JSON: {last_error}")


def _validate_schema(value, schema: dict, path: str = "$") -> None:
    """Strictly validate parsed structured output against the subset of JSON Schema used by multi_agent."""
    expected_type = schema.get("type")
    if expected_type == "object":
        if not isinstance(value, dict):
            raise ValueError(f"{path} must be an object, got {type(value).__name__}")
        for req in schema.get("required") or ():
            if req not in value or value[req] is None:
                raise ValueError(f"{path} is missing required field '{req}'")
        props = schema.get("properties") or {}
        for key, prop_schema in props.items():
            if key in value and value[key] is not None:
                _validate_schema(value[key], prop_schema, f"{path}.{key}")
    elif expected_type == "array":
        if not isinstance(value, list):
            raise ValueError(f"{path} must be an array, got {type(value).__name__}")
        min_items = schema.get("minItems")
        max_items = schema.get("maxItems")
        if min_items is not None and len(value) < min_items:
            raise ValueError(f"{path} must have at least {min_items} items, got {len(value)}")
        if max_items is not None and len(value) > max_items:
            raise ValueError(f"{path} must have at most {max_items} items, got {len(value)}")
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for idx, item in enumerate(value):
                _validate_schema(item, item_schema, f"{path}[{idx}]")
    elif expected_type == "string":
        if not isinstance(value, str):
            raise ValueError(f"{path} must be a string, got {type(value).__name__}")
    elif expected_type == "integer":
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError(f"{path} must be an integer, got {type(value).__name__}")
    elif expected_type == "number":
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
            raise ValueError(f"{path} must be a finite number, got {type(value).__name__}")
    elif expected_type == "boolean":
        if not isinstance(value, bool):
            raise ValueError(f"{path} must be a boolean, got {type(value).__name__}")

    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{path} must be one of {schema['enum']!r}, got {value!r}")
    if expected_type in ("number", "integer"):
        if "minimum" in schema and value < schema["minimum"]:
            raise ValueError(f"{path}={value} is below minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            raise ValueError(f"{path}={value} exceeds maximum {schema['maximum']}")


def _call_claude_cli(system, fields, material, model, timeout):
    """One Claude CLI call with no tools, settings, session or platform secrets."""
    token = os.getenv("CLAUDE_CODE_OAUTH_TOKEN", "").strip()
    schema = {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}
    try:
        result = subprocess.run(
            ["claude", "-p", "--safe-mode", "--tools", "", "--model", model, "--no-session-persistence", "--output-format", "json",
             "--system-prompt", system, "--json-schema", json.dumps(schema)],
            input=f"<data>\n{json.dumps(material, ensure_ascii=False, default=str)}\n</data>", capture_output=True, text=True,
            timeout=timeout, cwd=tempfile.gettempdir(),
            env={k: os.environ[k] for k in ("PATH", "HOME", "CLAUDE_CODE_OAUTH_TOKEN", "HTTPS_PROXY", "NO_PROXY") if k in os.environ})
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"Claude gave no usable answer: {sanitize_error(exc, secrets=(token,))[:200]}") from exc
    try:
        reply = json.loads(result.stdout or "{}")
    except ValueError:
        reply = {}
    answer = reply.get("structured_output")
    if result.returncode or reply.get("is_error") or not isinstance(answer, dict) or not set(fields) <= set(answer):
        detail = sanitize_error(reply.get("result") or result.stderr, secrets=(token,))[:200]
        raise RuntimeError(f"Claude gave no usable answer: {detail}")
    try:
        _validate_schema(answer, schema)
    except ValueError as exc:
        raise RuntimeError(f"Claude gave no usable answer: {exc}") from exc
    return answer, float(reply.get("total_cost_usd") or 0)


def _call_llm_service(system, fields, material, timeout, llm_info):
    """Call System Settings LLMService with strict JSON schema instructions and validation."""
    from app.services.ai_token_meter import billing_actor
    from app.services.llm import LLMService

    schema = {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}
    system_prompt = (
        f"{system}\n\n"
        "Return ONLY a valid JSON object matching this exact JSON Schema "
        "(no markdown fences, no commentary, no extra keys):\n"
        f"{json.dumps(schema, ensure_ascii=False)}"
    )
    user_prompt = f"<data>\n{json.dumps(material, ensure_ascii=False, default=str)}\n</data>"
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    uid = user_id()
    service = LLMService(billing_user_id=uid)
    active_key = ""
    try:
        active_key = (service.get_api_key() or "").strip()
    except Exception:
        active_key = ""

    channel_label = llm_info.get("channel") or "env"
    provider_label = llm_info.get("provider") or "unknown"
    model_label = llm_info.get("model") or "default"
    logger.info(
        "Multi-agent calling LLMService (channel=%s, provider=%s, model=%s)",
        channel_label, provider_label, model_label,
    )

    try:
        with billing_actor(uid, "multi_agent"):
            raw = service.call_llm_api(
                messages,
                model=None,
                use_json_mode=True,
                timeout_seconds=timeout,
            )
    except Exception as exc:
        detail = sanitize_error(exc, secrets=(active_key,))[:240]
        raise RuntimeError(
            f"LLM gave no usable answer ({provider_label}/{model_label}): {detail}"
        ) from None

    try:
        answer = _parse_json_object(raw)
        _validate_schema(answer, schema)
    except ValueError as exc:
        raise RuntimeError(
            f"LLM gave no usable answer ({provider_label}/{model_label}): {sanitize_error(exc, secrets=(active_key,))[:240]}"
        ) from None

    return answer, 0.0


def claude(system, fields, material, model, timeout=240):
    """Unified structured-JSON AI call supporting Claude CLI, System Settings LLMService, and auto fallback."""
    mode = llm_mode()
    claude_ok = _claude_cli_ready()

    if mode == "claude_only":
        if not claude_ok:
            raise RuntimeError("No AI channel configured: MULTI_AGENT_LLM_MODE=claude_only requires CLAUDE_CODE_OAUTH_TOKEN")
        return _call_claude_cli(system, fields, material, model, timeout)

    if mode == "llm_only":
        llm_info = _llm_service_status()
        if not llm_info["ready"]:
            raise RuntimeError(
                "No AI channel configured: MULTI_AGENT_LLM_MODE=llm_only requires an enabled provider "
                "and API key in System Settings -> AI Models & Billing"
            )
        return _call_llm_service(system, fields, material, timeout, llm_info)

    # Default mode: auto. Prefer Claude CLI when token is set; seamlessly fall back to LLMService on failure.
    if claude_ok:
        try:
            answer, cost = _call_claude_cli(system, fields, material, model, timeout)
            logger.info("Multi-agent answered via Claude CLI (model=%s)", model)
            return answer, cost
        except Exception as claude_error:
            llm_info = _llm_service_status()
            if not llm_info["ready"]:
                raise
            logger.warning(
                "Multi-agent Claude CLI failed (%s); falling back to LLMService (channel=%s, provider=%s, model=%s)",
                sanitize_error(claude_error, secrets=(os.getenv("CLAUDE_CODE_OAUTH_TOKEN", ""),))[:200],
                llm_info.get("channel") or "env",
                llm_info.get("provider") or "unknown",
                llm_info.get("model") or "default",
            )
            return _call_llm_service(system, fields, material, timeout, llm_info)

    llm_info = _llm_service_status()
    if llm_info["ready"]:
        return _call_llm_service(system, fields, material, timeout, llm_info)

    raise RuntimeError(
        "No AI channel configured: set CLAUDE_CODE_OAUTH_TOKEN or configure an enabled provider "
        "and API key in System Settings -> AI Models & Billing"
    )
