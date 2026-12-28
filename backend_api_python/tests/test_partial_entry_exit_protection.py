"""Regression tests for exits/stop-losses while a same-lane entry order is still open."""

from __future__ import annotations

import sqlite3
from types import SimpleNamespace

import pytest

from app.services.live_trading import position_query
from app.services.pending_orders import fill_records
from app.services.strategy_runtime import order_intents
from app.services.strategy_runtime.order_intents import OrderIntentService
from app.services.strategy_v2 import live_execution
from app.services.strategy_v2.live_execution import LiveOrderRequest, StrategyV2OrderGateway
from app.services.strategy_v2.protection import ProtectionSpec, ProtectionState
from app.services.strategy_v2.runtime import StrategyV2LiveSession
from app.services import trading_executor
from app.services.trading_executor import TradingExecutor


class _SQLiteCursor:
    def __init__(self, con: sqlite3.Connection):
        self._con = con
        self._cur = con.cursor()
        self.lastrowid = 0

    def execute(self, sql: str, params=()):
        translated = sql.replace("%s", "?")
        self._cur.execute(translated, tuple(params))
        self.lastrowid = int(self._cur.lastrowid or 0)

    def fetchone(self):
        row = self._cur.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self):
        return [dict(row) for row in self._cur.fetchall()]

    def close(self):
        self._cur.close()


class _SQLiteDb:
    def __init__(self, con: sqlite3.Connection):
        self._con = con

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def cursor(self):
        return _SQLiteCursor(self._con)

    def commit(self):
        self._con.commit()


def _pending_db():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute(
        """
        CREATE TABLE pending_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            strategy_id INTEGER,
            strategy_run_id INTEGER,
            order_intent_id INTEGER DEFAULT 0,
            symbol TEXT,
            signal_type TEXT,
            signal_ts INTEGER DEFAULT 0,
            market_type TEXT DEFAULT 'swap',
            order_type TEXT DEFAULT 'market',
            amount REAL DEFAULT 0,
            price REAL DEFAULT 0,
            filled REAL DEFAULT 0,
            execution_mode TEXT DEFAULT 'live',
            status TEXT DEFAULT 'pending',
            priority INTEGER DEFAULT 0,
            attempts INTEGER DEFAULT 0,
            max_attempts INTEGER DEFAULT 10,
            last_error TEXT DEFAULT '',
            payload_json TEXT DEFAULT '{}',
            idempotency_key TEXT UNIQUE,
            runtime_fencing_token INTEGER DEFAULT 0,
            exchange_id TEXT DEFAULT 'binance',
            credential_id INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    con.execute(
        """
        CREATE TABLE strategy_order_intents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            strategy_run_id INTEGER,
            strategy_id INTEGER,
            client_order_id TEXT DEFAULT '',
            status TEXT DEFAULT 'intent_created',
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    con.execute(
        """
        CREATE TABLE strategy_order_fills (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_intent_id INTEGER,
            strategy_run_id INTEGER,
            strategy_id INTEGER,
            exchange_id TEXT DEFAULT '',
            exchange_order_id TEXT DEFAULT '',
            exchange_fill_id TEXT DEFAULT '',
            side TEXT DEFAULT '',
            position_side TEXT DEFAULT '',
            price REAL DEFAULT 0,
            quantity REAL DEFAULT 0,
            notional REAL DEFAULT 0,
            fee REAL DEFAULT 0,
            fee_ccy TEXT DEFAULT '',
            credential_id INTEGER DEFAULT 0,
            commission_quote REAL,
            fee_status TEXT DEFAULT 'pending',
            filled_at TEXT DEFAULT CURRENT_TIMESTAMP,
            raw_json TEXT DEFAULT '{}'
        )
        """
    )
    return con


def _request(action: str, **overrides) -> LiveOrderRequest:
    values = {
        "strategy_id": 7,
        "strategy_run_id": 42,
        "user_id": 12,
        "symbol": "BTC/USDT",
        "action": action,
        "quantity": 1.0,
        "reference_price": 100.0,
        "signal_timestamp": 123,
        "market_type": "swap",
        "execution_mode": "live",
        "exchange_id": "binance",
        "credential_id": 1,
    }
    values.update(overrides)
    return LiveOrderRequest(**values)


@pytest.mark.parametrize("market_type,entry_action,exit_action", [
    ("swap", "open_long", "close_long"),
    ("swap", "open_long", "reduce_long"),
    ("swap", "add_long", "close_long"),
    ("swap", "open_short", "close_short"),
    ("swap", "open_short", "reduce_short"),
    ("swap", "add_short", "close_short"),
    ("spot", "open_long", "close_long"),
    ("spot", "open_long", "reduce_long"),
    ("spot", "add_long", "close_long"),
])
@pytest.mark.parametrize("entry_status", ["sent", "syncing", "reconciling"])
def test_live_exit_is_not_blocked_by_resting_partial_entry(
    monkeypatch, market_type, entry_action, exit_action, entry_status,
):
    with _pending_db() as con:
        con.execute(
            """
            INSERT INTO pending_orders
              (user_id, strategy_id, strategy_run_id, symbol, signal_type, market_type,
               amount, filled, execution_mode, status, idempotency_key)
            VALUES (12, 7, 42, 'BTC/USDT', ?, ?, 3.0, 1.0, 'live', ?, 'entry-1')
            """,
            (entry_action, market_type, entry_status),
        )
        monkeypatch.setattr(live_execution, "get_db_connection", lambda: _SQLiteDb(con))
        gateway = StrategyV2OrderGateway()
        assert gateway.has_inflight(_request(exit_action, market_type=market_type)) is False


@pytest.mark.parametrize("entry_status", ["pending", "processing"])
@pytest.mark.parametrize("entry_action,exit_action", [
    ("open_long", "close_long"),
    ("open_short", "close_short"),
])
def test_live_exit_still_waits_while_entry_is_pending_or_processing(
    monkeypatch, entry_status, entry_action, exit_action,
):
    with _pending_db() as con:
        con.execute(
            """
            INSERT INTO pending_orders
              (user_id, strategy_id, strategy_run_id, symbol, signal_type, market_type,
               amount, filled, execution_mode, status, idempotency_key)
            VALUES (12, 7, 42, 'BTC/USDT', ?, 'swap', 3.0, 0.0, 'live', ?, 'entry-pending')
            """,
            (entry_action, entry_status),
        )
        monkeypatch.setattr(live_execution, "get_db_connection", lambda: _SQLiteDb(con))
        assert StrategyV2OrderGateway().has_inflight(_request(exit_action)) is True


@pytest.mark.parametrize("existing_exit,new_exit", [
    ("close_long", "close_long"),
    ("close_long", "reduce_long"),
    ("reduce_long", "close_long"),
    ("close_short", "close_short"),
    ("reduce_short", "close_short"),
])
@pytest.mark.parametrize("exit_status", ["pending", "processing", "sent", "syncing", "reconciling"])
def test_inflight_exit_still_blocks_duplicate_exit_even_with_resting_entry(
    monkeypatch, existing_exit, new_exit, exit_status,
):
    entry_action = "open_short" if existing_exit.endswith("_short") else "open_long"
    with _pending_db() as con:
        con.execute(
            """
            INSERT INTO pending_orders
              (user_id, strategy_id, strategy_run_id, symbol, signal_type, market_type,
               amount, filled, execution_mode, status, idempotency_key)
            VALUES
              (12, 7, 42, 'BTC/USDT', ?, 'swap', 3.0, 1.0, 'live', 'sent', 'entry-1'),
              (12, 7, 42, 'BTC/USDT', ?, 'swap', 1.0, 0.0, 'live', ?, 'exit-1')
            """,
            (entry_action, existing_exit, exit_status),
        )
        monkeypatch.setattr(live_execution, "get_db_connection", lambda: _SQLiteDb(con))
        assert StrategyV2OrderGateway().has_inflight(_request(new_exit)) is True


@pytest.mark.parametrize("existing_action,new_entry", [
    ("open_long", "open_long"),
    ("open_long", "add_long"),
    ("close_long", "open_long"),
    ("open_short", "add_short"),
    ("close_short", "open_short"),
])
def test_resting_order_still_blocks_new_same_lane_entry(monkeypatch, existing_action, new_entry):
    with _pending_db() as con:
        con.execute(
            """
            INSERT INTO pending_orders
              (user_id, strategy_id, strategy_run_id, symbol, signal_type, market_type,
               amount, filled, execution_mode, status, idempotency_key)
            VALUES (12, 7, 42, 'BTC/USDT', ?, 'swap', 3.0, 1.0, 'live', 'sent', 'order-1')
            """,
            (existing_action,),
        )
        monkeypatch.setattr(live_execution, "get_db_connection", lambda: _SQLiteDb(con))
        assert StrategyV2OrderGateway().has_inflight(_request(new_entry)) is True


def test_executor_queues_exit_while_partial_entry_rests_and_blocks_duplicate_close(monkeypatch):
    with _pending_db() as con:
        con.execute(
            """
            INSERT INTO pending_orders
              (user_id, strategy_id, strategy_run_id, symbol, signal_type, market_type,
               amount, filled, execution_mode, status, idempotency_key)
            VALUES (12, 7, 42, 'BTC/USDT', 'open_long', 'swap', 3.0, 1.0, 'live', 'sent', 'entry-1')
            """
        )
        monkeypatch.setattr(live_execution, "get_db_connection", lambda: _SQLiteDb(con))
        monkeypatch.setattr(trading_executor, "append_strategy_log", lambda *_a, **_k: None)

        submitted = []

        class Gateway(StrategyV2OrderGateway):
            def submit(self, request):
                submitted.append(request)
                con.execute(
                    """
                    INSERT INTO pending_orders
                      (user_id, strategy_id, strategy_run_id, symbol, signal_type, market_type,
                       amount, filled, execution_mode, status, idempotency_key)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 0.0, 'live', 'pending', ?)
                    """,
                    (
                        request.user_id, request.strategy_id, request.strategy_run_id,
                        request.symbol, request.action, request.market_type,
                        request.quantity, f"exit-{len(submitted)}",
                    ),
                )
                return 100 + len(submitted)

        executor = TradingExecutor.__new__(TradingExecutor)
        executor._unknown_protection = {}
        executor.runtime_guard = None
        executor.runtime_fencing_token = lambda _sid: 0
        executor._load_strategy = lambda _sid: {
            "user_id": 12,
            "status": "running",
            "direction_mode": "one_way",
            "trading_config": {},
        }
        executor.order_gateway = Gateway()

        first = executor._execute_signal(
            strategy_id=7,
            strategy_run_id=42,
            symbol="BTC/USDT",
            signal_type="close_long",
            script_base_qty=1.0,
            current_price=89.0,
            market_type="swap",
            execution_mode="live",
            leverage=2.0,
            initial_capital=1_000.0,
            signal_ts=200,
            signal_reason="stop_loss",
        )
        duplicate = executor._execute_signal(
            strategy_id=7,
            strategy_run_id=42,
            symbol="BTC/USDT",
            signal_type="close_long",
            script_base_qty=1.0,
            current_price=88.0,
            market_type="swap",
            execution_mode="live",
            leverage=2.0,
            initial_capital=1_000.0,
            signal_ts=201,
            signal_reason="stop_loss",
        )

        assert first is True
        assert duplicate is False
        assert [(req.action, req.quantity) for req in submitted] == [("close_long", 1.0)]


@pytest.mark.parametrize("terminal_status", ["filled", "cancelled", "rejected", "failed", "expired"])
def test_record_runtime_fill_never_downgrades_terminal_intent_status(monkeypatch, terminal_status):
    with _pending_db() as con:
        con.execute(
            """
            INSERT INTO strategy_order_intents (id, strategy_run_id, strategy_id, client_order_id, status)
            VALUES (55, 42, 7, 'protection-v2:1', ?)
            """,
            (terminal_status,),
        )
        # SQLite does not support partial-index ON CONFLICT in the exact Postgres form,
        # so wrap execute to keep the SQL assertion focused on status preservation.
        class _CompatCursor(_SQLiteCursor):
            def execute(self, sql: str, params=()):
                cleaned = sql.replace(
                    "ON CONFLICT (exchange_id, credential_id, exchange_fill_id)\n                WHERE exchange_fill_id <> '' DO NOTHING",
                    "",
                ).replace("NOW()", "CURRENT_TIMESTAMP")
                super().execute(cleaned, params)

        class _CompatDb(_SQLiteDb):
            def cursor(self):
                return _CompatCursor(self._con)

        monkeypatch.setattr(fill_records, "get_db_connection", lambda: _CompatDb(con))
        fill_records._record_runtime_fill(
            strategy_id=7,
            strategy_run_id=42,
            order_intent_id=55,
            signal_type="close_long",
            price=89.0,
            quantity=1.0,
            fee=0.0,
            fee_ccy="USDT",
            exchange_id="binance",
            exchange_order_id="ex-1",
            raw_fill={},
        )
        fills = con.execute("SELECT COUNT(*) AS c FROM strategy_order_fills WHERE order_intent_id = 55").fetchone()
        assert fills["c"] == 1
        row = con.execute("SELECT status FROM strategy_order_intents WHERE id = 55").fetchone()
        assert row["status"] == terminal_status


def test_order_intent_statuses_distinguish_posted_and_unposted_fills(monkeypatch):
    with _pending_db() as con:
        con.execute(
            """
            INSERT INTO strategy_order_intents (id, strategy_run_id, strategy_id, client_order_id, status)
            VALUES (55, 42, 7, 'exit-ref-1', 'filled')
            """
        )
        con.execute(
            """
            INSERT INTO pending_orders
              (user_id, strategy_id, strategy_run_id, order_intent_id, symbol, signal_type,
               amount, filled, execution_mode, status, idempotency_key)
            VALUES (12, 7, 42, 55, 'BTC/USDT', 'close_long', 1.0, 1.0, 'live', 'filled', 'exit-1')
            """
        )

        class _AnyCursor(_SQLiteCursor):
            def execute(self, sql: str, params=()):
                expanded_params = []
                rewritten = sql
                for param in params:
                    if isinstance(param, list):
                        placeholders = ", ".join(["?"] * len(param))
                        rewritten = rewritten.replace("= ANY(%s)", f"IN ({placeholders})", 1)
                        expanded_params.extend(param)
                    else:
                        rewritten = rewritten.replace("%s", "?", 1)
                        expanded_params.append(param)
                self._cur.execute(rewritten, tuple(expanded_params))

        class _AnyDb(_SQLiteDb):
            def cursor(self):
                return _AnyCursor(self._con)

        monkeypatch.setattr(order_intents, "get_db_connection", lambda: _AnyDb(con))
        service = OrderIntentService(strategy_id=7, strategy_run_id=42)

        # Before persist_strategy_fill commits strategy_order_fills, ledger_reconciled must be False.
        before = service.statuses_by_client_order_ids(["exit-ref-1"])["exit-ref-1"]
        assert before["status"] == "filled"
        assert before["filled_quantity"] == 0.0
        assert before["ledger_reconciled"] is False

        # Once persist_strategy_fill posts the fill, ledger_reconciled flips to True.
        con.execute(
            """
            INSERT INTO strategy_order_fills
              (order_intent_id, strategy_run_id, strategy_id, quantity, notional, fee)
            VALUES (55, 42, 7, 1.0, 89.0, 0.0)
            """
        )
        after = service.statuses_by_client_order_ids(["exit-ref-1"])["exit-ref-1"]
        assert after["status"] == "filled"
        assert after["filled_quantity"] == pytest.approx(1.0)
        assert after["ledger_reconciled"] is True


def _bare_live_session(key: str, *, side: str, stop_price: float) -> StrategyV2LiveSession:
    session = StrategyV2LiveSession.__new__(StrategyV2LiveSession)
    session.portal = SimpleNamespace(resolve_key=lambda sym: key)
    session.portfolio = SimpleNamespace(positions={}, available_cash=1000.0, total_value=1000.0)
    statuses: dict[str, dict] = {}
    session.context = SimpleNamespace(
        current_dt="2026-01-01T00:00:00Z",
        _order_sequence=0,
        update_order_statuses=lambda vals: statuses.update({k: dict(v) for k, v in vals.items()}),
        get_order_status=lambda ref: dict(statuses.get(str(ref or ""), {"status": "unknown", "filled_quantity": 0.0})),
        order_references=lambda: set(statuses),
        set_last_exit_reason=lambda *_a, **_k: None,
    )
    from app.services.strategy_v2.protection import ProtectionEngine

    session.protection_engine = ProtectionEngine()
    spec = ProtectionSpec(stop_loss_price=stop_price)
    session.protection_specs = {key: spec}
    session.protection_states = {
        key: ProtectionState.open(
            symbol=key,
            side=side,
            entry_price=100.0,
            spec=spec,
            opened_at="2026-01-01T00:00:00Z",
        )
    }
    session._protection_exit_pending = set()
    session._protection_exit_targets = {}
    session._protection_exit_reasons = {}
    session._protection_exit_orders = {}
    return session


@pytest.mark.parametrize("side,stop_price,trigger_price", [
    ("long", 90.0, 89.0),
    ("short", 110.0, 111.0),
])
@pytest.mark.parametrize("extra_entry_fill", [0.5, 1.0, 2.0])
def test_protection_exit_rearms_for_remainder_when_entry_fills_more_during_exit(
    side, stop_price, trigger_price, extra_entry_fill,
):
    key = "Crypto:BTC/USDT@binance:swap"
    session = _bare_live_session(key, side=side, stop_price=stop_price)
    session.synchronize_positions({key: {"side": side, "amount": 1.0, "avg_cost": 100.0}})

    first_exits = session.evaluate_protections({key: trigger_price}, timestamp="2026-01-01T00:00:10Z")
    assert len(first_exits) == 1
    first_ref = first_exits[0].client_order_id

    # Before the exit fill is posted to the ledger, the latch must stay locked (no duplicate close).
    session.context.update_order_statuses({
        first_ref: {"status": "filled", "filled_quantity": 0.0, "ledger_reconciled": False},
    })
    session.synchronize_positions({key: {"side": side, "amount": 1.0, "avg_cost": 100.0}})
    assert key in session.pending_protection_exit_symbols()
    assert session.evaluate_protections({key: trigger_price}, timestamp="2026-01-01T00:00:11Z") == []

    # Now both the first exit (-1.0) and additional entry fill (+extra_entry_fill) are posted.
    session.context.update_order_statuses({
        first_ref: {"status": "filled", "filled_quantity": 1.0, "ledger_reconciled": True},
    })
    session.synchronize_positions({key: {"side": side, "amount": extra_entry_fill, "avg_cost": 100.0}})
    assert key not in session.pending_protection_exit_symbols()

    second_exits = session.evaluate_protections({key: trigger_price}, timestamp="2026-01-01T00:00:12Z")
    assert len(second_exits) == 1
    assert second_exits[0].reason == "stop_loss"
    assert second_exits[0].value == 0.0
    assert second_exits[0].client_order_id != first_ref


@pytest.mark.parametrize("market_type,pos_side", [
    ("swap", "long"),
    ("swap", "short"),
    ("spot", "long"),
])
def test_reduce_only_resolution_caps_exit_to_filled_position_never_over_closing(
    monkeypatch, market_type, pos_side,
):
    monkeypatch.setattr(position_query, "fetch_position_size_for_side", lambda *_a, **_k: 1.0)
    monkeypatch.setattr(position_query, "fetch_allocated_position_size", lambda **_k: 1.0)

    resolved, meta = position_query.resolve_reduce_only_quantity(
        strategy_id=7,
        symbol="BTC/USDT",
        pos_side=pos_side,
        requested_amount=3.0,  # full entry size instead of filled 1.0 must still be capped
        client=object(),
        market_type=market_type,
        exchange_config={"exchange_id": "binance"},
        allow_exchange_fallback=False,
        user_id=12,
        credential_id=1,
        exchange_position_qty=1.0,
    )
    assert resolved == pytest.approx(1.0)
    assert meta["capped_by"] == "db"


def test_restore_protection_snapshot_does_not_overwrite_loaded_exit_status():
    key = "Crypto:BTC/USDT@binance:swap"
    session = _bare_live_session(key, side="long", stop_price=90.0)
    session.synchronize_positions({key: {"side": "long", "amount": 1.0, "avg_cost": 100.0}})
    first_ref = session.evaluate_protections({key: 89.0}, timestamp="2026-01-01T00:00:10Z")[0].client_order_id

    loaded = {"client_order_id": first_ref, "status": "filled", "filled_quantity": 1.0, "ledger_reconciled": True}
    session.context.update_order_statuses({first_ref: loaded})
    session.restore_protection_snapshot(session.protection_snapshot())

    assert session.context.get_order_status(first_ref) == loaded
