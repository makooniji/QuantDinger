"""Unit tests for multi-agent LLMService integration, fallback, schema validation, and secret safety."""
from __future__ import annotations

import json
import logging
import os
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.services import ai_token_catalog, llm
from app.services.ai_token_pricing import MeteringError
from app.services.multi_agent import common, desk, lab, signals


DUMMY_CLAUDE_TOKEN = "sk-ant-oat01-dummy-claude-token-1234567890"
DUMMY_LLM_KEY = "sk-proj-dummy-provider-secret-key-9876543210"
DUMMY_CHANNEL = {
    "id": "openai-primary",
    "provider": "openai",
    "base_url": "https://api.openai.com/v1",
    "default_model": "gpt-5.4",
    "enabled": True,
    "models": [{"id": "gpt-5.4", "enabled": True, "usage_verified": True}],
}


_REAL_SYNC_ENV = common._sync_runtime_llm_env
_REAL_LOAD_CATALOG = ai_token_catalog.load_catalog
_REAL_SELECTED_CHANNEL = ai_token_catalog.selected_channel
_REAL_CHANNEL_KEY = ai_token_catalog.channel_key


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch):
    """Keep tests deterministic and independent of host env or live DB."""
    for key in (
        "CLAUDE_CODE_OAUTH_TOKEN",
        "MULTI_AGENT_LLM_MODE",
        "MULTI_AGENT_DESK_HOURS_BJ",
        "MULTI_AGENT_LAB_ENABLED",
        "LLM_PROVIDER",
        "OPENAI_API_KEY",
        "OPENROUTER_API_KEY",
        "DEEPSEEK_API_KEY",
        "GOOGLE_API_KEY",
        "GROK_API_KEY",
        "ATLASCLOUD_API_KEY",
        "CUSTOM_API_KEY",
        "CUSTOM_API_URL",
        "CUSTOM_MODEL",
        "MINIMAX_API_KEY",
        "LITELLM_API_KEY",
        "BILLING_ENABLED",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(common, "_env_file_stamp", None)
    monkeypatch.setattr(common, "_env_file_snapshot", {})
    monkeypatch.setattr(common, "_sync_runtime_llm_env", lambda extra_keys=(): None)
    monkeypatch.setattr(llm, "selected_channel", lambda: None)
    monkeypatch.setattr(ai_token_catalog, "load_catalog", lambda: {"channels": [], "selected_channel": ""})
    from app.utils.config_loader import clear_config_cache

    clear_config_cache()
    yield
    clear_config_cache()


def _configure_system_channel(monkeypatch, channel=None, api_key=DUMMY_LLM_KEY):
    active = dict(channel or DUMMY_CHANNEL)
    monkeypatch.setattr(llm, "selected_channel", lambda: active)
    monkeypatch.setattr(llm, "channel_key", lambda _ch: api_key)


def test_claude_cli_success_without_touching_llm_service(monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", DUMMY_CLAUDE_TOKEN)
    _configure_system_channel(monkeypatch)
    llm_called = []

    def fake_run(command, **kwargs):
        return SimpleNamespace(
            stdout=json.dumps({"structured_output": {"verdict": "enter", "reason": "趋势清晰"}, "total_cost_usd": 0.05}),
            stderr="",
            returncode=0,
        )

    monkeypatch.setattr(common.subprocess, "run", fake_run)
    monkeypatch.setattr(llm.LLMService, "call_llm_api", lambda *a, **kw: llm_called.append((a, kw)) or "{}")

    answer, cost = common.claude(signals.SYSTEM, signals.SCHEMA, {"signal": {}}, desk.MODEL)
    assert answer == {"verdict": "enter", "reason": "趋势清晰"}
    assert cost == 0.05
    assert llm_called == []


def test_claude_quota_limit_falls_back_to_system_settings_llm_service(monkeypatch, caplog):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", DUMMY_CLAUDE_TOKEN)
    _configure_system_channel(monkeypatch)
    captured = {}

    def fake_run(command, **kwargs):
        return SimpleNamespace(
            stdout=json.dumps({"is_error": True, "result": "You've hit your 5-hour limit · resets 8pm (UTC)"}),
            stderr="",
            returncode=1,
        )

    def fake_call_llm(self, messages, model=None, use_json_mode=True, timeout_seconds=None, **kwargs):
        captured["model"] = model
        captured["use_json_mode"] = use_json_mode
        captured["timeout_seconds"] = timeout_seconds
        captured["messages"] = messages
        captured["billing_user_id"] = self.billing_user_id
        return json.dumps({"headline": "偏多震荡", "report": "短线均线多头排列。", "rating": "Overweight"})

    monkeypatch.setattr(common.subprocess, "run", fake_run)
    monkeypatch.setattr(llm.LLMService, "call_llm_api", fake_call_llm)

    with caplog.at_level(logging.INFO, logger=common.logger.name):
        answer, cost = common.claude(desk.COMMON + desk.ROLES["manager"], desk.SCHEMAS["manager"], {"price": 95000}, desk.MODEL, timeout=180)

    assert answer == {"headline": "偏多震荡", "report": "短线均线多头排列。", "rating": "Overweight"}
    assert cost == 0.0
    assert captured["model"] is None  # Uses System Settings default model, not Claude alias "sonnet"
    assert captured["use_json_mode"] is True
    assert captured["timeout_seconds"] == 180
    assert "<data>" in captured["messages"][1]["content"]
    assert "falling back to LLMService" in caplog.text
    assert "openai-primary" in caplog.text
    assert "gpt-5.4" in caplog.text
    assert DUMMY_LLM_KEY not in caplog.text
    assert DUMMY_CLAUDE_TOKEN not in caplog.text


def test_claude_quota_without_llm_fallback_preserves_quota_error(monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", DUMMY_CLAUDE_TOKEN)

    def fake_run(command, **kwargs):
        return SimpleNamespace(
            stdout=json.dumps({"is_error": True, "result": "You've hit your 5-hour limit · resets 8pm (UTC)"}),
            stderr="",
            returncode=1,
        )

    monkeypatch.setattr(common.subprocess, "run", fake_run)

    with pytest.raises(RuntimeError, match="hit your 5-hour limit"):
        common.claude("s", signals.SCHEMA, {}, desk.MODEL)


def test_no_claude_token_routes_directly_to_llm_service(monkeypatch):
    _configure_system_channel(monkeypatch)
    subprocess_called = []

    def fail_if_called(*args, **kwargs):
        subprocess_called.append(True)
        raise AssertionError("Claude CLI must not be invoked when CLAUDE_CODE_OAUTH_TOKEN is unset")

    monkeypatch.setattr(common.subprocess, "run", fail_if_called)
    monkeypatch.setattr(
        llm.LLMService,
        "call_llm_api",
        lambda self, messages, **kwargs: '```json\n{"verdict": "wait", "reason": "波动放大先观望"}\n```',
    )

    answer, cost = common.claude(signals.SYSTEM, signals.SCHEMA, {"signal": {}}, desk.MODEL)
    assert answer == {"verdict": "wait", "reason": "波动放大先观望"}
    assert cost == 0.0
    assert subprocess_called == []


def test_llm_only_mode_skips_claude_even_when_token_exists(monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", DUMMY_CLAUDE_TOKEN)
    monkeypatch.setenv("MULTI_AGENT_LLM_MODE", "llm_only")
    _configure_system_channel(monkeypatch)

    monkeypatch.setattr(
        common.subprocess,
        "run",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("Claude CLI must not run in llm_only mode")),
    )
    monkeypatch.setattr(
        llm.LLMService,
        "call_llm_api",
        lambda self, messages, **kwargs: json.dumps({"headline": "风控中性", "report": "控制半仓", "max_weight": 0.25}),
    )

    answer, cost = common.claude("s", desk.SCHEMAS["risk"], {}, desk.MODEL)
    assert answer["max_weight"] == 0.25
    assert cost == 0.0


def test_claude_only_mode_never_falls_back_to_llm_service(monkeypatch):
    monkeypatch.setenv("MULTI_AGENT_LLM_MODE", "claude_only")
    _configure_system_channel(monkeypatch)

    assert common.claude_ready() is False
    with pytest.raises(RuntimeError, match="claude_only"):
        common.claude("s", signals.SCHEMA, {}, desk.MODEL)

    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", DUMMY_CLAUDE_TOKEN)
    monkeypatch.setattr(
        common.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(stdout="", stderr="rate limit exceeded", returncode=1),
    )
    monkeypatch.setattr(
        llm.LLMService,
        "call_llm_api",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("LLMService must not run in claude_only mode")),
    )
    with pytest.raises(RuntimeError, match="Claude gave no usable answer"):
        common.claude("s", signals.SCHEMA, {}, desk.MODEL)


def test_unconfigured_system_settings_raises_clear_error_and_signals_reason(monkeypatch):
    assert common.claude_ready() is False
    with pytest.raises(RuntimeError, match="No AI channel configured"):
        common.claude("s", signals.SCHEMA, {}, desk.MODEL)

    verdict = signals.analyze(1, {"id": 9, "strategy_id": 1, "strategy_name": "S", "symbol": "BTC/USDT", "side": "long", "price": 90000})
    assert verdict["verdict"] == "unknown"
    assert "系统设置" in verdict["reason"]


@pytest.mark.parametrize(
    "raw_reply,fields,expected",
    [
        (
            '{"verdict": "enter", "reason": "突破有效"}',
            signals.SCHEMA,
            {"verdict": "enter", "reason": "突破有效"},
        ),
        (
            '```json\n{"headline": "多头占优", "report": "均线发散", "rating": "Buy"}\n```',
            desk.SCHEMAS["manager"],
            {"headline": "多头占优", "report": "均线发散", "rating": "Buy"},
        ),
        (
            '以下是分析结果：\n```\n{"headline": "消息平淡", "report": "无重大冲击", "events": [{"id": 2, "why": "ETF 大幅流入"}]}\n```\n请查收。',
            desk.SCHEMAS["news"],
            {"headline": "消息平淡", "report": "无重大冲击", "events": [{"id": 2, "why": "ETF 大幅流入"}]},
        ),
        (
            json.dumps({
                "ideas": [{
                    "name": "均线突破",
                    "hypothesis": "趋势延续",
                    "source": "own",
                    "timeframe": "4h",
                    "stop_loss_pct": 0.08,
                    "params": [{"name": "n", "value": 20}],
                    "code": "def want_long(bars, P, holding):\n    return True",
                }]
            }),
            {"ideas": {"type": "array", "minItems": 1, "maxItems": 1, "items": lab.IDEA}},
            None,
        ),
    ],
)
def test_structured_json_parsing_and_schema_validation_accepts_valid_outputs(monkeypatch, raw_reply, fields, expected):
    _configure_system_channel(monkeypatch)
    monkeypatch.setattr(llm.LLMService, "call_llm_api", lambda self, messages, **kwargs: raw_reply)

    answer, cost = common.claude("sys", fields, {"k": "v"}, desk.MODEL)
    assert cost == 0.0
    if expected is not None:
        assert answer == expected
    else:
        assert len(answer["ideas"]) == 1 and answer["ideas"][0]["timeframe"] == "4h"


@pytest.mark.parametrize(
    "raw_reply,fields,error_hint",
    [
        ("", signals.SCHEMA, "empty response"),
        ("not json at all", signals.SCHEMA, "invalid JSON"),
        ('["enter", "ok"]', signals.SCHEMA, "expected JSON object"),
        ('{"verdict": "enter"}', signals.SCHEMA, "missing required field 'reason'"),
        ('{"verdict": "maybe", "reason": "不确定"}', signals.SCHEMA, "must be one of"),
        ('{"headline": "h", "report": "r", "max_weight": 0.9}', desk.SCHEMAS["risk"], "exceeds maximum"),
        ('{"headline": "h", "report": "r", "max_weight": true}', desk.SCHEMAS["risk"], "finite number"),
        ('{"headline": "h", "report": "r", "events": [{"id": 1.5, "why": "x"}]}', desk.SCHEMAS["news"], "must be an integer"),
        (
            '{"headline": "h", "report": "r", "events": [{"id": 1, "why": "a"}, {"id": 2, "why": "b"}, {"id": 3, "why": "c"}]}',
            desk.SCHEMAS["news"],
            "at most 2 items",
        ),
        (
            '{"ideas": []}',
            {"ideas": {"type": "array", "minItems": 2, "maxItems": 2, "items": lab.IDEA}},
            "at least 2 items",
        ),
    ],
)
def test_structured_json_validation_rejects_malformed_or_nonconforming_outputs(monkeypatch, raw_reply, fields, error_hint):
    _configure_system_channel(monkeypatch)
    monkeypatch.setattr(llm.LLMService, "call_llm_api", lambda self, messages, **kwargs: raw_reply)

    with pytest.raises(RuntimeError, match=error_hint):
        common.claude("sys", fields, {"k": "v"}, desk.MODEL)


def test_readiness_and_llm_status_reflect_channel_combinations_without_secrets(monkeypatch):
    # Neither configured
    status = common.llm_status()
    assert status["ready"] is False
    assert status["active_channel"] == "none"
    assert status["fallback_channel"] is None
    assert common.claude_ready() is False

    # System Settings configured only -> ready via llm
    _configure_system_channel(monkeypatch)
    status = common.llm_status()
    assert status["ready"] is True
    assert status["active_channel"] == "llm"
    assert status["fallback_channel"] is None
    assert status["claude_ready"] is False
    assert status["llm_ready"] is True
    assert status["llm_provider"] == "openai"
    assert status["llm_channel"] == "openai-primary"
    assert status["llm_model"] == "gpt-5.4"
    assert common.claude_ready() is True
    assert DUMMY_LLM_KEY not in json.dumps(status)

    # Both Claude CLI and System Settings configured -> claude primary, llm fallback
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", DUMMY_CLAUDE_TOKEN)
    status = common.llm_status()
    assert status["ready"] is True
    assert status["active_channel"] == "claude"
    assert status["fallback_channel"] == "llm"
    assert DUMMY_CLAUDE_TOKEN not in json.dumps(status)
    assert DUMMY_LLM_KEY not in json.dumps(status)

    # Catalog table missing / DB unavailable -> gracefully reports llm_ready=False without crashing
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN")
    monkeypatch.setattr(llm, "selected_channel", lambda: (_ for _ in ()).throw(MeteringError("meter_schema_not_ready")))
    status = common.llm_status()
    assert status["ready"] is False
    assert status["llm_ready"] is False


def test_secret_redaction_in_errors_and_signals(monkeypatch):
    _configure_system_channel(monkeypatch, api_key=DUMMY_LLM_KEY)
    custom_secret = "super-secret-custom-token-value"
    _configure_system_channel(monkeypatch, api_key=custom_secret)

    def leak_error(*args, **kwargs):
        raise RuntimeError(
            f"Upstream rejected Authorization: Bearer {custom_secret} "
            f"url=https://api.example.com?api_key={custom_secret} key={DUMMY_LLM_KEY}"
        )

    monkeypatch.setattr(llm.LLMService, "call_llm_api", leak_error)

    with pytest.raises(RuntimeError) as exc_info:
        common.claude("s", signals.SCHEMA, {}, desk.MODEL)
    message = str(exc_info.value)
    assert custom_secret not in message
    assert DUMMY_LLM_KEY not in message
    assert "<redacted>" in message

    # Also verify signals.analyze never leaks secrets into analysis.reason
    with patch.object(signals.desk, "klines", side_effect=RuntimeError(f"failed with api_key={DUMMY_LLM_KEY}")):
        result = signals.analyze(1, {"id": 5, "strategy_id": 1, "strategy_name": "S", "symbol": "BTC/USDT", "side": "long", "price": 100})
    assert result["verdict"] == "unknown"
    assert DUMMY_LLM_KEY not in result["reason"]


def test_claude_cli_missing_binary_falls_back_to_llm_service(monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", DUMMY_CLAUDE_TOKEN)
    _configure_system_channel(monkeypatch)

    def missing_binary(*args, **kwargs):
        raise FileNotFoundError("claude")

    monkeypatch.setattr(common.subprocess, "run", missing_binary)
    monkeypatch.setattr(
        llm.LLMService,
        "call_llm_api",
        lambda self, messages, **kwargs: json.dumps({"verdict": "enter", "reason": "形态完整"}),
    )

    answer, cost = common.claude(signals.SYSTEM, signals.SCHEMA, {}, desk.MODEL)
    assert answer == {"verdict": "enter", "reason": "形态完整"}
    assert cost == 0.0


def test_lab_explain_handles_llm_and_unconfigured_errors():
    batch = {"finished_at": 1700000000, "started_at": 1700000000}
    assert lab.explain({**batch, "error": "RuntimeError: LLM gave no usable answer (openai/gpt-5.4): invalid JSON"}).startswith("AI 模型没有给出可用的想法：")
    assert lab.explain({**batch, "error": "RuntimeError: No AI channel configured: set key"}).startswith("AI 模型没有给出可用的想法：")


def test_dynamic_env_sync_updates_only_llm_keys_without_clobbering_topology(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("REDIS_HOST=localhost\nOPENAI_API_KEY=\nMULTI_AGENT_LLM_MODE=auto\n", encoding="utf-8")

    with patch.dict(os.environ, {"QUANTDINGER_ENV_FILE": str(env_file), "REDIS_HOST": "redis"}, clear=False):
        os.environ.pop("OPENAI_API_KEY", None)
        os.environ.pop("MULTI_AGENT_LLM_MODE", None)
        monkeypatch.setattr(common, "_env_file_stamp", None)
        monkeypatch.setattr(common, "_env_file_snapshot", {})
        monkeypatch.setattr(common, "_sync_runtime_llm_env", _REAL_SYNC_ENV)

        # First sync records baseline without touching REDIS_HOST
        common._sync_runtime_llm_env()
        assert os.environ["REDIS_HOST"] == "redis"
        assert os.environ.get("OPENAI_API_KEY", "") == ""

        # Simulate admin updating .env on disk
        env_file.write_text(
            f"REDIS_HOST=bad-host\nOPENAI_API_KEY={DUMMY_LLM_KEY}\nMULTI_AGENT_LLM_MODE=llm_only\n",
            encoding="utf-8",
        )
        st = env_file.stat()
        os.utime(env_file, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))

        common._sync_runtime_llm_env()
        assert os.environ["OPENAI_API_KEY"] == DUMMY_LLM_KEY
        assert os.environ["MULTI_AGENT_LLM_MODE"] == "llm_only"
        assert os.environ["REDIS_HOST"] == "redis", "container topology env must not be overwritten"


def test_desk_view_reports_ready_when_system_settings_llm_configured(monkeypatch):
    _configure_system_channel(monkeypatch)
    account_row = {
        "user_id": 1,
        "cash": 1000.0,
        "btc": 0.0,
        "entry": 0.0,
        "peak": 1000.0,
        "first_price": 90000.0,
        "halted": False,
        "worker_seen_at": 1797508800,
        "claude_ready": False,  # stale DB heartbeat before next worker tick
    }

    def fake_rows(sql, *args):
        if "qd_agent_desk_accounts" in sql:
            return [account_row]
        return []

    monkeypatch.setattr(desk, "rows", fake_rows)
    view = desk.view(1)
    assert view["claude_ready"] is True
    assert view["llm_status"]["active_channel"] == "llm"
    assert view["llm_status"]["llm_provider"] == "openai"
    assert view["llm_status"]["llm_model"] == "gpt-5.4"
    assert DUMMY_LLM_KEY not in json.dumps(view)


@pytest.mark.skipif(not os.environ.get("QD_TEST_POSTGRES_DSN"), reason="Isolated PostgreSQL DSN required")
def test_postgres_catalog_save_is_immediately_visible_to_multi_agent(monkeypatch):
    """Verify saving a channel + API key in qd_ai_meter_config takes effect immediately without restart."""
    from contextlib import contextmanager
    from pathlib import Path
    from uuid import uuid4

    import psycopg2
    from psycopg2.extras import RealDictCursor

    from app.utils.db_postgres import PostgresCursor

    dsn = os.environ["QD_TEST_POSTGRES_DSN"]
    schema = "qd_ma_llm_pg_" + uuid4().hex

    @contextmanager
    def connect():
        native = psycopg2.connect(dsn, options=f"-c search_path={schema}")
        try:
            yield SimpleNamespace(cursor=lambda: PostgresCursor(native.cursor(cursor_factory=RealDictCursor)), commit=native.commit)
        finally:
            native.close()

    admin = psycopg2.connect(dsn)
    admin.autocommit = True
    admin.cursor().execute(f"CREATE SCHEMA {schema}")
    try:
        monkeypatch.setenv("CREDENTIAL_ENCRYPTION_KEY", "test-only-fernet-seed-for-isolated-pg-run-0123456789")
        monkeypatch.setattr(common, "get_db_connection", connect)
        monkeypatch.setattr(ai_token_catalog, "get_db_connection", connect)
        monkeypatch.setattr(llm, "selected_channel", _REAL_SELECTED_CHANNEL)
        monkeypatch.setattr(llm, "channel_key", _REAL_CHANNEL_KEY)
        monkeypatch.setattr(ai_token_catalog, "load_catalog", _REAL_LOAD_CATALOG)

        mig_dir = Path(__file__).parents[1] / "migrations"
        with common.cursor() as cur:
            cur.execute("CREATE TABLE qd_users (id INTEGER PRIMARY KEY, credits NUMERIC(24,6) DEFAULT 0)")
            cur.execute("CREATE TABLE qd_credits_log (id SERIAL PRIMARY KEY, user_id INTEGER, amount NUMERIC(24,6), balance_after NUMERIC(24,6))")
            cur.execute("INSERT INTO qd_users VALUES (1, 0)")
            cur.execute((mig_dir / "20261206_ai_token_billing.sql").read_text())
            cur.execute((mig_dir / "20261217_multi_agent.sql").read_text())

        # Before admin configures a channel in System Settings -> not ready
        assert common.claude_ready() is False
        common.heartbeat(1, desk.CASH)
        assert desk.view(1)["claude_ready"] is False

        # Admin saves a channel + API key via System Settings (AI Models & Billing)
        saved = ai_token_catalog.save_catalog({
            "revision": 1,
            "selected_channel": "openai-live",
            "channels": [{
                "id": "openai-live",
                "provider": "openai",
                "base_url": "https://api.openai.com/v1",
                "default_model": "gpt-5.4",
                "enabled": True,
                "api_key": DUMMY_LLM_KEY,
                "models": [{
                    "id": "gpt-5.4",
                    "enabled": True,
                    "usage_verified": True,
                    "max_input": 128000,
                    "max_output": 8192,
                    "rates": {"input": "1", "output": "2", "cache_read": None, "cache_write": None},
                }],
            }],
        })
        assert saved["selected_channel"] == "openai-live"

        # Worker immediately sees the new channel & decrypted key on the very next check (no restart!)
        status = common.llm_status()
        assert status["ready"] is True
        assert status["active_channel"] == "llm"
        assert status["llm_channel"] == "openai-live"
        assert status["llm_provider"] == "openai"
        assert status["llm_model"] == "gpt-5.4"
        assert DUMMY_LLM_KEY not in json.dumps(status)
        assert common.claude_ready() is True
        common.heartbeat(1, desk.CASH)
        assert desk.view(1)["claude_ready"] is True
    finally:
        admin.cursor().execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        admin.close()
