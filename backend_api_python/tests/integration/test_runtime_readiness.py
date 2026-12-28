"""Generation/lease acknowledgements against an isolated PostgreSQL schema."""

import os
import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from app.services.strategy_command_repository import StrategyCommandRepository
from app.services.strategy_event_subscriptions import StrategyEventSubscriptionRepository
from app.services.strategy_runtime.identity import ensure_strategy_run
from app.services.trading_executor import TradingExecutor
from app.utils import db_postgres as pg


@pytest.fixture
def runtime_db(monkeypatch):
    dsn = os.environ.get("QD_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("QD_TEST_POSTGRES_DSN is required")
    import psycopg2
    from psycopg2 import sql
    from psycopg2.pool import ThreadedConnectionPool

    schema = "qd_runtime_test_" + uuid4().hex
    admin = psycopg2.connect(dsn)
    admin.autocommit = True
    tables = (
        "qd_strategies_trading", "qd_strategy_commands", "qd_strategy_runtime_leases",
        "qd_strategy_event_subscriptions", "strategy_runs", "strategy_runtime_state",
        "strategy_runtime_events", "strategy_order_intents",
        "pending_orders", "strategy_order_fills", "qd_strategy_virtual_trades",
        "qd_strategy_virtual_orders", "qd_execution_events", "qd_grid_actor_events",
        "qd_live_order_bindings", "qd_live_order_binding_identifiers",
        "qd_strategy_trades", "qd_strategy_positions", "qd_strategy_virtual_positions", "qd_strategy_virtual_accounts",
    )
    with admin.cursor() as cur:
        cur.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        for table in tables:
            cur.execute(sql.SQL("CREATE TABLE {}.{} (LIKE public.{} INCLUDING DEFAULTS INCLUDING INDEXES)").format(
                sql.Identifier(schema), sql.Identifier(table), sql.Identifier(table),
            ))
            if table not in {"qd_strategy_runtime_leases", "qd_strategy_event_subscriptions",
                             "qd_strategy_virtual_accounts"}:
                cur.execute(sql.SQL("CREATE SEQUENCE {}.{}").format(sql.Identifier(schema), sql.Identifier(table + "_ids")))
                cur.execute(sql.SQL("ALTER TABLE {}.{} ALTER COLUMN id SET DEFAULT nextval(%s)").format(
                    sql.Identifier(schema), sql.Identifier(table),
                ), (schema + "." + table + "_ids",))
    pool = ThreadedConnectionPool(1, 5, dsn, options=f"-c search_path={schema}")
    monkeypatch.setattr(pg, "_get_connection_pool", lambda: pool)
    monkeypatch.setattr(pg, "_acquire_conn_with_wait", lambda p: p.getconn())

    def query(statement, params=()):
        with pg.get_pg_connection() as db:
            cur = db.cursor()
            cur.execute(statement, params)
            result = cur.fetchall() if cur._cursor.description else []
            db.commit()
            cur.close()
            return result

    query("""INSERT INTO qd_strategies_trading
        (id, user_id, strategy_name, status, desired_runtime_epoch)
        VALUES (1324, 1, 'daily test', 'running', 6)""")
    query("""INSERT INTO strategy_runs (id, strategy_id, runtime_epoch)
        VALUES (4360, 1324, 1)""")
    query("SELECT setval(%s, 4360)", (schema + ".strategy_runs_ids",))
    query("""INSERT INTO qd_strategy_event_subscriptions
        (strategy_id, event_type, partition_key, timeframe, strategy_shard)
        VALUES (1324, 'market.bar.closed.v1', 'daily-test', '1d', 44)""")
    try:
        yield query, StrategyCommandRepository(), StrategyEventSubscriptionRepository()
    finally:
        pool.closeall()
        with admin.cursor() as cur:
            cur.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
        admin.close()


def test_old_virtual_grid_cannot_lock_a_new_risk_exit(runtime_db):
    from dataclasses import replace
    from app.services.strategy_v2.live_execution import LiveOrderRequest, StrategyV2OrderGateway

    query, _, _ = runtime_db
    query("""WITH orders AS (
        INSERT INTO pending_orders
          (strategy_id,strategy_run_id,user_id,symbol,signal_type,status,execution_mode,idempotency_key)
        SELECT 1324,4360,1,'BTC/USDT','open_long','sent','signal','level-' || n
        FROM generate_series(1,171) n RETURNING id
    )
    INSERT INTO qd_strategy_virtual_orders
      (strategy_id,strategy_run_id,user_id,pending_order_id,symbol,action,order_type,status)
    SELECT 1324,4360,1,id,'BTC/USDT','open_long','limit','open' FROM orders""")
    gateway = StrategyV2OrderGateway()
    order = LiveOrderRequest(
        strategy_id=1324, strategy_run_id=4361, user_id=1, symbol="BTC/USDT",
        action="close_long", quantity=1, reference_price=10, signal_timestamp=1,
        market_type="swap", execution_mode="signal",
    )
    assert not gateway.has_inflight(order)
    assert gateway.has_inflight(replace(order, strategy_run_id=4360))
    assert gateway.has_inflight(replace(order, execution_mode="live"))
    query("UPDATE pending_orders SET status='processing' WHERE idempotency_key='level-1'")
    assert gateway.has_inflight(order)


def test_binding_wait_yields_oldest_slot_without_recording_a_failure(runtime_db):
    from app.services.execution_streams.repository import ExecutionEventRepository

    query, _, _ = runtime_db
    query("""INSERT INTO qd_execution_events (event_key,exchange_id,occurred_at,received_at)
          VALUES ('old','okx',NOW(),NOW()-INTERVAL '20 seconds'),('new','okx',NOW(),NOW())""")
    repo = ExecutionEventRepository()
    old, new = repo.pending(limit=2)
    assert old["event_key"] == "old"
    repo.defer_binding_lookup(old["id"], 3.0)
    assert repo.pending(limit=1)[0]["id"] == new["id"]
    row = query("SELECT * FROM qd_execution_events WHERE id=%s", (old["id"],))[0]
    assert row["processed_at"] is None and row["process_attempts"] == 0 and not row["process_error"]
    query("UPDATE qd_execution_events SET next_attempt_at=NOW()")
    assert repo.pending(limit=1)[0]["id"] == old["id"]


def test_history_health_reads_only_latest_indexed_rows(runtime_db, monkeypatch):
    from app.services.strategy_runtime import health
    query, _, _ = runtime_db
    query("INSERT INTO strategy_runs (id,strategy_id,runtime_epoch) VALUES (4361,1324,6)")
    query("""INSERT INTO strategy_runtime_state (strategy_run_id,strategy_id,state_key,state_json)
        VALUES (4360,1324,'health','{"last_heartbeat_at":999,"last_error":"old"}'),
               (4361,1324,'health','{"last_heartbeat_at":1000}'),
               (4361,1324,'params','{"last_heartbeat_at":2000}')""")
    query("""INSERT INTO strategy_runtime_events (strategy_run_id,strategy_id,event_type,message,created_at)
        SELECT 4361,1324,'test',n::text,TIMESTAMP '2026-11-22' FROM generate_series(1,10000) n""")
    query("ANALYZE strategy_runtime_events")
    statements = []

    def read(sql, params):
        statements.append((sql, params))
        return query(sql, params)

    monkeypatch.setattr(health, '_query', read)
    snapshots = {1324: health._empty_snapshot()}
    health._load_latest_runs(snapshots, '%s', [1324])
    health._load_health_state(snapshots, '%s', [1324])
    health._load_latest_events(snapshots, '%s', [1324])
    assert snapshots[1324]['run_id'] == 4361
    assert snapshots[1324]['last_heartbeat_at'] == 1000
    assert snapshots[1324]['last_error'] == ''
    assert snapshots[1324]['last_event_message'] == '10000'
    sql, params = statements[-1]
    plan = query('EXPLAIN (ANALYZE, FORMAT JSON) ' + sql, params)[0]['QUERY PLAN'][0]['Plan']

    def nodes(plan):
        yield plan
        for child in plan.get('Plans', []):
            yield from nodes(child)

    scans = [node for node in nodes(plan) if node.get('Relation Name') == 'strategy_runtime_events']
    assert len(scans) == 1
    assert scans[0]['Node Type'] in {'Index Scan', 'Index Only Scan'}
    assert scans[0]['Actual Rows'] == 1


def test_health_pending_orders_and_latest_fills_keep_run_and_mode_isolation(runtime_db):
    from app.services.strategy_runtime import health
    query, _, _ = runtime_db
    query("UPDATE qd_strategies_trading SET execution_mode='live' WHERE id=1324")
    query("INSERT INTO strategy_runs (id,strategy_id,runtime_epoch) VALUES (4361,1324,6)")
    query("""INSERT INTO pending_orders (strategy_id,strategy_run_id,user_id,symbol,signal_type,idempotency_key,status)
        VALUES (1324,4360,1,'BTC/USDT','open_long','old','failed'),
               (1324,4361,1,'BTC/USDT','open_long','new','pending')""")
    query("""INSERT INTO strategy_order_fills (strategy_id,filled_at)
        VALUES (1324,'2026-11-21'),(1324,'2026-11-22')""")
    query("""INSERT INTO qd_strategy_virtual_trades
        (user_id,strategy_id,virtual_order_id,pending_order_id,symbol,type,side,created_at)
        VALUES (1,1324,1,1,'BTC/USDT','open_long','long','2026-11-23')""")
    snapshots = {1324: health._empty_snapshot()}
    health._load_latest_runs(snapshots, '%s', [1324])
    health._load_pending_orders(snapshots, '%s', [1324])
    health._load_latest_fills(snapshots, '%s', [1324])
    assert snapshots[1324]['pending_orders'] == 1
    assert snapshots[1324]['historical_failed_orders'] == 0
    assert snapshots[1324]['last_fill_at'].isoformat().startswith('2026-11-22')
    query("UPDATE qd_strategies_trading SET execution_mode='signal' WHERE id=1324")
    health._load_latest_fills(snapshots, '%s', [1324])
    assert snapshots[1324]['last_fill_at'].isoformat().startswith('2026-11-23')


def test_old_healthy_daily_run_does_not_satisfy_new_start(runtime_db):
    query, repository, subscriptions = runtime_db
    token = repository.acquire_strategy_lease(strategy_id=1324, owner_id="evaluator", lease_seconds=30)
    assert subscriptions.unready_strategy_ids() == [1324]
    assert not repository.acknowledge_runtime_ready(strategy_id=1324, run_id=4360, epoch=1, token=token)
    assert not repository.runtime_request(1324)["ready"]
    run = ensure_strategy_run(strategy_id=1324, runtime_epoch=6)
    assert run.runtime_epoch == 6 and run.strategy_run_id > 4360
    assert repository.acknowledge_runtime_ready(strategy_id=1324, run_id=run.strategy_run_id, epoch=6, token=token)
    assert repository.runtime_request(1324)["ready"]
    assert subscriptions.unready_strategy_ids() == []
    assert query("SELECT runtime_status FROM strategy_runs WHERE id = 4360")[0]["runtime_status"] == "stopped"


def test_command_startup_clock_resets_only_on_expired_claim_handoff(runtime_db):
    query, repository, _ = runtime_db
    command = repository.enqueue(strategy_id=1324, command_type="start", user_id=1)
    first = repository.claim_next(owner_id="worker-old", lease_seconds=30, max_attempts=3)
    assert first.id == command.id
    query("UPDATE qd_strategy_commands SET claimed_at=NOW()-INTERVAL '10 minutes' WHERE id=%s", (command.id,))
    repository.defer_start(command.id, owner_id="worker-old", result={"status": "starting"})
    query("UPDATE qd_strategy_commands SET available_at=NOW() WHERE id=%s", (command.id,))
    same = repository.claim_next(owner_id="worker-old", lease_seconds=30, max_attempts=3)
    assert same.elapsed_seconds >= 600
    repository.defer_start(command.id, owner_id="worker-old", result={"status": "starting"})
    query("UPDATE qd_strategy_commands SET available_at=NOW() WHERE id=%s", (command.id,))
    other = repository.claim_next(owner_id="other-controller", lease_seconds=30, max_attempts=3)
    assert other.id == command.id
    assert other.elapsed_seconds >= 600
    query("UPDATE qd_strategy_commands SET lease_expires_at=NOW()-INTERVAL '1 second' WHERE id=%s", (command.id,))
    replacement = repository.claim_next(owner_id="worker-new", lease_seconds=30, max_attempts=3)
    assert replacement.id == command.id
    assert replacement.elapsed_seconds < 5


@pytest.mark.parametrize("new_owner", ["evaluator", "replacement"])
def test_lease_takeover_requires_fresh_readiness_even_for_same_owner(runtime_db, new_owner):
    from app.services.strategy_runtime import health

    def ready():
        snapshots = {1324: health._empty_snapshot()}
        health._load_runtime_leases(snapshots, "%s", [1324])
        assert snapshots[1324]["runtime_lease_active"]
        return snapshots[1324]["runtime_ready"]

    query, repository, subscriptions = runtime_db
    run = ensure_strategy_run(strategy_id=1324, runtime_epoch=6)
    token = repository.acquire_strategy_lease(strategy_id=1324, owner_id="evaluator", lease_seconds=30)
    assert repository.acknowledge_runtime_ready(strategy_id=1324, run_id=run.strategy_run_id, epoch=6, token=token)
    query("UPDATE qd_strategy_runtime_leases SET lease_expires_at = NOW() - INTERVAL '1 second'")
    newer = repository.acquire_strategy_lease(strategy_id=1324, owner_id=new_owner, lease_seconds=30)
    assert newer > token
    assert not ready()
    assert subscriptions.unready_strategy_ids() == [1324]
    assert not repository.acknowledge_runtime_ready(strategy_id=1324, run_id=run.strategy_run_id, epoch=6, token=token)
    assert repository.acknowledge_runtime_ready(strategy_id=1324, run_id=run.strategy_run_id, epoch=6, token=newer)
    assert ready()


def test_start_polling_is_durable_without_consuming_failure_attempts(runtime_db):
    query, repository, _ = runtime_db
    command = repository.enqueue(strategy_id=1324, command_type="start")
    assert command.payload["requested_runtime_epoch"] == 6
    claimed = repository.claim_next(owner_id="controller", lease_seconds=30, max_attempts=3)
    assert claimed.id == command.id and claimed.attempts == 1
    repository.defer_start(claimed.id, owner_id="controller", result={"status": "starting", "runtime_epoch": 6})
    query("""UPDATE qd_strategy_commands SET available_at = NOW(),
        claimed_at = NOW() - INTERVAL '200 seconds' WHERE id = %s""", (command.id,))
    retried = repository.claim_next(owner_id="other-controller", lease_seconds=30, max_attempts=3)
    assert retried.id == command.id and retried.attempts == 1
    assert retried.elapsed_seconds >= 200
    assert retried.result["status"] == "starting"


def test_remote_restart_is_claimable_and_advances_epoch_only_once(runtime_db):
    _, repository, _ = runtime_db
    repository.acquire_strategy_lease(strategy_id=1324, owner_id="remote-evaluator", lease_seconds=30)
    command = repository.enqueue(strategy_id=1324, command_type="restart", user_id=1)
    claimed = repository.claim_next(owner_id="controller", lease_seconds=30, max_attempts=3)
    assert claimed.id == command.id
    assert repository.begin_restart(claimed) == 7
    assert repository.begin_restart(claimed) == 7
    assert repository.runtime_request(1324)["desired_runtime_epoch"] == 7
    assert not repository.has_active_strategy_lease(1324)
    assert repository.get(command.id).payload["runtime_epoch"] == 7


def test_pending_stop_blocks_preparation_and_late_failure_cannot_stop_new_epoch(runtime_db):
    query, repository, subscriptions = runtime_db
    assert subscriptions.unready_strategy_ids() == [1324]
    repository.enqueue(strategy_id=1324, command_type="stop")
    assert subscriptions.unready_strategy_ids() == []
    TradingExecutor._mark_stopped(1324, expected_epoch=1)
    assert repository.runtime_request(1324)["status"] == "running"
    TradingExecutor._mark_stopped(1324, expected_epoch=6)
    assert repository.runtime_request(1324)["status"] == "stopped"
    assert not repository.acknowledge_runtime_ready(strategy_id=1324, run_id=4360, epoch=6, token=1)


def test_commands_for_one_strategy_cannot_run_on_two_controllers(runtime_db):
    _, repository, _ = runtime_db
    start = repository.enqueue(strategy_id=1324, command_type="start")
    repository.enqueue(strategy_id=1324, command_type="stop")
    assert repository.claim_next(owner_id="a", lease_seconds=30, max_attempts=3).id == start.id
    assert repository.claim_next(owner_id="b", lease_seconds=30, max_attempts=3) is None


def test_concurrent_claimers_never_execute_two_commands_for_one_strategy(runtime_db):
    query, repository, _ = runtime_db
    repository.enqueue(strategy_id=1324, command_type="start")
    repository.enqueue(strategy_id=1324, command_type="stop")
    with ThreadPoolExecutor(max_workers=2) as pool:
        for _ in range(20):
            query("UPDATE qd_strategy_commands SET status = 'pending', attempts = 0, lease_expires_at = NULL")
            barrier = threading.Barrier(2)

            def claim(owner):
                barrier.wait(timeout=5)
                return repository.claim_next(owner_id=owner, lease_seconds=30, max_attempts=3)

            results = list(pool.map(claim, ("a", "b")))
            assert sum(result is not None for result in results) == 1



class ProtectionRig:
    """Runs the real runtime loop and state SQL with synthetic prices, positions and orders."""

    SID, KEY, STOP = 1324, "Crypto:BTC/USDT@binance:swap", 50162.78
    SOURCE = f'''
def initialize(context):
    g.symbol = "{KEY}"
    context.set_universe([g.symbol])
    context.subscribe(frequency="15m")
    context.set_metadata(direction_mode="one_way")

def handle_data(context, data):
    if context.params.get("enter") and get_position(g.symbol).amount == 0:
        order_target_percent(g.symbol, -0.95, reason="entry", stop_loss_price={STOP})
'''

    def __init__(self, monkeypatch, query, mode):
        self.patch, self.query, self.mode, self.epoch = monkeypatch, query, mode, 6
        self.position, self.logs, self.stopped, self.notices = None, [], [], []
        query("DELETE FROM strategy_runs")

    def hold(self, amount=0.02, avg_cost=45578.69925, side="short"):
        self.position = {self.KEY: {"side": side, "amount": amount, "avg_cost": avg_cost, "last_price": avg_cost}}

    def runs(self):
        return self.query("SELECT id, runtime_status FROM strategy_runs WHERE strategy_id = %s ORDER BY id", (self.SID,))

    def executor(self):
        from app.services import trading_executor as rt
        self.patch.setattr(rt, "append_strategy_log", lambda _sid, level, text: self.logs.append((level, text)))
        self.patch.setattr("app.services.grid.runner.shutdown_grid_for_strategy", lambda _sid: None)
        self.patch.setattr("app.services.virtual_trading.cancel_virtual_limit_orders", lambda _sid: 0)
        self.patch.setattr("app.services.strategy_lifecycle.notify_unknown_protection",
                           lambda _sid, _strategy, run, legs: self.notices.append((run, list(legs))), raising=False)
        return rt.TradingExecutor(external_bar_triggers=False)

    def run(self, prices, *, enter=False, handoff=True):
        """One runtime lifetime; a handoff leaves the run open, as a process restart does.

        A callable among the prices happens just before the next cycle.
        """
        from unittest.mock import Mock

        import pandas as pd

        from app.services import trading_executor as rt, virtual_trading

        executor, orders, ticks, price = self.executor(), [], iter(prices), [45000.0]
        end = pd.Timestamp.now(tz="UTC").tz_localize(None).floor("15min") - pd.Timedelta("15min")
        frame = pd.DataFrame({"open": 45000.0, "high": 45010.0, "low": 44990.0, "close": 45000.0, "volume": 1.0},
                             index=pd.date_range(end=end, periods=50, freq="15min"))
        member = {"key": self.KEY, "market": "Crypto", "symbol": "BTC/USDT",
                  "market_type": self.KEY.rsplit(":", 1)[-1], "exchange_id": "binance"}
        strategy = {"id": self.SID, "user_id": 1, "execution_mode": self.mode, "initial_capital": 1000,
                    "desired_runtime_epoch": self.epoch, "trading_config": {"params": {"enter": enter}}}

        def running(*_args):
            price[0] = next(ticks, None)
            while callable(price[0]):
                price[0]()
                price[0] = next(ticks, None)
            self.blocked = bool(getattr(executor, "_unknown_protection", {}).get(self.SID))
            return price[0] is not None

        def submit(**kwargs):
            orders.append((price[0], kwargs["intent"].reason, kwargs["intent"].value))
            if kwargs["intent"].reason == "entry":
                self.hold()
            return True

        def quote(*_args, **_kwargs):
            return {self.KEY: price[0] or 45000.0}

        self.patch.setenv("SHARED_PUBLIC_MARKET_FEED_ENABLED", "0")
        self.patch.setattr(rt.StrategyV2BacktestService, "resolve_candidates", lambda *a, **k: ([dict(member)], 0))
        self.patch.setattr(rt.StrategyV2BacktestService, "fetch_frequency_frames",
                           Mock(return_value=({"15m": {self.KEY: frame}}, [])))
        self.patch.setattr(rt, "persist_cancellations", Mock())
        self.patch.setattr(virtual_trading, "reconcile_virtual_tick", Mock(return_value=False))
        self.patch.setattr("app.services.live_trading.records.mark_live_positions", Mock())
        for name, value in {
            "_load_strategy": lambda _sid: strategy, "_load_source": lambda _s: (1, self.SOURCE),
            "_load_schedule_timezone": lambda _uid: "UTC", "_live_prices": quote, "_execution_account_prices": quote,
            "_positions_by_symbol": lambda *a, **k: self.position or {},
            "_calculate_current_equity": lambda *a, **k: 1000.0, "_register_event_subscriptions": lambda *a: None,
            "_heartbeat": Mock(), "_is_strategy_running": running, "_execute_strategy_v2_intent": submit,
            "_mark_stopped": lambda *a, **k: self.stopped.append(a),
        }.items():
            self.patch.setattr(executor, name, value)
        if handoff:
            executor._runtime_handoff_ids.add(self.SID)
        try:
            for _delay in executor._run_strategy_loop(self.SID):
                pass
        finally:
            executor.close()
        return orders

    def stop(self):
        executor = self.executor()
        try:
            assert executor.stop_strategy(self.SID, persist_status=False)
        finally:
            executor.close()

    def warnings(self, *levels):
        return [text for level, text in self.logs if level in (levels or ("warning",))]


PROTECTION_TICKS = [50100.0, 50200.0, 51000.0]
PROTECTION_EXIT = [(50200.0, "stop_loss", 0.0)]


@pytest.fixture(params=["signal", "live"])
def protected(request, monkeypatch, runtime_db):
    """A run that opened a protected short through the strategy's own order."""
    rig = ProtectionRig(monkeypatch, runtime_db[0], request.param)
    assert [item[1] for item in rig.run([45000.0, 45000.0], enter=True)] == ["entry"]
    assert len(rig.runs()) == 1
    return rig


def test_process_restart_keeps_the_stop_in_the_same_run(protected):
    assert protected.run(PROTECTION_TICKS) == PROTECTION_EXIT
    assert len(protected.runs()) == 1


@pytest.mark.parametrize("new_generation", [True, False], ids=["restart-command", "same-epoch-run-replaced"])
def test_new_run_keeps_the_stop_and_closes_at_the_stop_price(protected, new_generation):
    protected.stop()
    protected.epoch += int(new_generation)
    # Starting must not place anything, so an exchange-side stop is never doubled.
    assert protected.run([45000.0]) == []
    assert protected.run(PROTECTION_TICKS) == PROTECTION_EXIT
    assert [row["runtime_status"] for row in protected.runs()] == ["stopped", "running"]
    assert protected.warnings() == []


def test_stop_survives_repeated_stop_and_start_and_a_gap_beyond_it(protected):
    for _ in range(3):
        protected.stop()
        protected.epoch += 1
        assert protected.run([45000.0]) == []
    protected.stop()
    protected.epoch += 1
    assert protected.run([60000.0]) == [(60000.0, "stop_loss", 0.0)]


@pytest.mark.parametrize("change", [
    {"amount": 0.01}, {"amount": 0.03, "avg_cost": 46000.0}, {"avg_cost": 48000.0}, {"side": "long"},
], ids=["reduced", "scaled-in", "reopened", "reversed"])
def test_new_run_never_applies_an_old_stop_to_a_position_without_recorded_fills(protected, change):
    protected.stop()
    protected.epoch += 1
    protected.hold(**change)
    assert protected.run([PROTECTION_TICKS[0], *PROTECTION_TICKS]) == []
    assert len(protected.warnings("error")) == 1 and "could not be determined" in protected.warnings("error")[0]
    assert protected.blocked and len(protected.notices) == 1


def test_flat_strategy_starts_a_new_run_silently(protected):
    protected.stop()
    protected.epoch += 1
    protected.position = None
    assert protected.run(PROTECTION_TICKS) == []
    assert protected.warnings() == []


def _fail_reads(monkeypatch, module, count):
    real, remaining = module.get_db_connection, [count]

    def flaky():
        if remaining[0]:
            remaining[0] -= 1
            raise TimeoutError("database timeout")
        return real()

    monkeypatch.setattr(module, "get_db_connection", flaky)
    return remaining


def test_unreadable_own_state_never_becomes_a_missing_stop(protected, monkeypatch):
    from app.services import trading_executor as rt
    from app.services.strategy_runtime import state

    real_retry = getattr(rt, "read_state_with_retry", None)
    monkeypatch.setattr(rt, "read_state_with_retry",
                        lambda read, stop: real_retry(read, stop, delays=(0.0, 0.0, 0.0)), raising=False)
    remaining = _fail_reads(monkeypatch, state, 2)
    assert protected.run([45000.0]) == [] and remaining == [0]

    # A longer outage ends this start only: no stopped status, no closed run, no overwrite.
    remaining[0] = 4
    assert protected.run(PROTECTION_TICKS, handoff=False) == []
    assert protected.stopped == []
    assert [row["runtime_status"] for row in protected.runs()] == ["running"]
    assert protected.run(PROTECTION_TICKS) == PROTECTION_EXIT


def test_new_run_keeps_polling_until_the_previous_protection_is_readable(protected, monkeypatch):
    from app.services.strategy_runtime import protection_carryover

    protected.stop()
    protected.epoch += 1
    remaining = _fail_reads(monkeypatch, protection_carryover, 7)
    assert protected.run([51000.0] * 7 + PROTECTION_TICKS) == PROTECTION_EXIT
    assert remaining == [0] and protected.stopped == []
    assert protected.warnings() == ["strategyRuntime.stateUnavailable"]


def test_lease_loss_with_the_old_runtime_alive_keeps_run_and_stop(protected, monkeypatch):
    from unittest.mock import Mock

    from app.services import distributed_runtime_host as hosts

    class Runtime:
        alive = True

        def is_alive(self):
            return self.alive

        def cancel(self):
            pass

        def join(self, timeout=None):
            self.alive = False

    heartbeat = Mock()
    heartbeat.strategy_valid.return_value = False
    monkeypatch.setattr(hosts, "LeaseHeartbeat", lambda *_a: heartbeat)
    monkeypatch.setattr(hosts, "append_strategy_log", lambda *_a: None)
    repository = Mock()
    repository.runtime_request.return_value = {"status": "running", "desired_runtime_epoch": protected.epoch}
    repository.acquire_strategy_lease.return_value = 9
    executor = protected.executor()
    monkeypatch.setattr(executor, "start_strategy", lambda _sid: False)
    host = hosts.DistributedRuntimeHost(owner_id="evaluator", executor=executor, repository=repository)
    host._owned_strategies.add(protected.SID)
    host._owned_epochs[protected.SID] = protected.epoch
    executor.running_strategies[protected.SID] = Runtime()
    host._lease_lost("strategy", protected.SID)
    host.prepare(protected.SID)
    executor.close()

    assert [row["runtime_status"] for row in protected.runs()] == ["running"]
    assert protected.run(PROTECTION_TICKS) == PROTECTION_EXIT


class LedgerRig(ProtectionRig):
    """The runtime loop on positions written by the real fill accounting; the venue is never contacted."""

    SOURCE = """
def initialize(context):
    g.symbol = "%s"
    context.set_universe([g.symbol])
    context.subscribe(frequency="15m")
    context.set_metadata(direction_mode="one_way")

def handle_data(context, data):
    pass
"""

    def __init__(self, monkeypatch, query, mode, market, side):
        from app.services.live_trading.leg_context import LegContext
        from app.services.pending_orders import fill_records

        self.KEY, self.market, self.side = f"Crypto:BTC/USDT@binance:{market}", market, side
        self.SOURCE = self.SOURCE % self.KEY
        super().__init__(monkeypatch, query, mode)
        query("UPDATE qd_strategies_trading SET execution_mode = %s, initial_capital = 100000, market_type = %s",
              (mode, market))
        monkeypatch.setattr(fill_records, "resolve_leg_context", lambda **kw: LegContext(
            market_type=market, credential_id=1, pending_order_id=kw["pending_order_id"]))
        monkeypatch.setattr(fill_records, "invalidate_position_sync_snapshot_for_exchange", lambda **kw: None)
        monkeypatch.setattr("app.services.live_trading.records._get_user_id_from_strategy", lambda *_a: 1)

    @property
    def position(self):
        from app.services.strategy_runtime.live_portfolio import positions_by_symbol

        executor = self.executor()
        try:
            member = {"key": self.KEY, "symbol": "BTC/USDT", "market_type": self.market}
            return positions_by_symbol(executor, self.SID, [member], {"market_type": self.market})
        finally:
            executor.close()

    @position.setter
    def position(self, _value):
        """The ledger owns positions here."""

    @property
    def run_id(self):
        return self.runs()[-1]["id"]

    def stop_price(self, distance):
        return 100.0 - distance if self.side == "long" else 100.0 + distance

    def order(self, quantity=1.0, *, action="open", distance=10.0, run=None, **values):
        """An order accepted by the venue, stored the way the order gateway stores it."""
        import json

        protection = {"stop_loss_price": self.stop_price(distance)} if distance else {}
        signal = f"{action}_{self.side}"
        row = {"user_id": 1, "strategy_id": self.SID, "strategy_run_id": run or self.run_id, "symbol": "BTC/USDT",
               "signal_type": signal, "market_type": self.market, "amount": quantity, "price": 100.0,
               "execution_mode": self.mode}
        payload = {**row, "protection": protection, "ref_price": 100.0, "order_type": "market",
                   "sizing": {"commission_rate": 0.0, "slippage_rate": 0.0}, **values}
        key = uuid4().hex
        self.query(f"""INSERT INTO pending_orders ({", ".join(row)}, status, payload_json, idempotency_key)
                       VALUES ({", ".join(["%s"] * len(row))}, 'sent', %s, %s)""",
                   (*row.values(), json.dumps(payload), key))
        return self.query("SELECT id FROM pending_orders WHERE idempotency_key = %s", (key,))[0]["id"]

    def fill(self, order_id, total=1.0, average=100.0, *, action="open", run=None, status="filled", fees=None):
        """A venue report carries the order's cumulative fill, so it can repeat or arrive late."""
        if self.mode == "signal":
            from app.services.virtual_trading import settle_virtual_pending_order

            self.query("""UPDATE pending_orders SET payload_json = (payload_json::jsonb || jsonb_build_object(
                          'ref_price', %s::float, '_virtual_fill_price', %s::float))::text WHERE id = %s""",
                       (average, average, order_id))
            assert settle_virtual_pending_order(order_id)["status"] == "filled"
            return
        from app.services.pending_orders.fill_records import persist_strategy_fill

        order = self.query("SELECT strategy_run_id FROM pending_orders WHERE id = %s", (order_id,))[0]
        persist_strategy_fill(
            strategy_id=self.SID, symbol="BTC/USDT", signal_type=f"{action}_{self.side}", filled=total,
            avg_price=average, cumulative_filled=total, cumulative_average_price=average, cumulative_fees=fees or {},
            exchange_config={"exchange_id": "binance"}, market_type=self.market, order_id=order_id,
            strategy_run_id=run or order["strategy_run_id"],
        )
        self.query("UPDATE pending_orders SET status = %s, filled = GREATEST(filled, %s) WHERE id = %s",
                   (status, total, order_id))

    def restart(self):
        self.stop()
        self.epoch += 1

    def ticks(self, distance):
        """A price just inside the stop, then one just beyond it."""
        return [self.stop_price(distance - 0.1), self.stop_price(distance + 0.1)]

    def exits_at(self, distance):
        return [(self.stop_price(distance + 0.1), "stop_loss", 0.0)]


LIVE_LEGS = [("live", "swap", "long"), ("live", "swap", "short"), ("live", "spot", "long")]
ALL_LEGS = [*LIVE_LEGS, ("signal", "swap", "long"), ("signal", "swap", "short"), ("signal", "spot", "long")]


def _ledger_rig(monkeypatch, runtime_db, leg):
    rig = LedgerRig(monkeypatch, runtime_db[0], *leg)
    assert rig.run([100.0]) == [] and _clean(rig), rig.logs
    return rig


@pytest.fixture(params=LIVE_LEGS, ids="-".join)
def late(request, monkeypatch, runtime_db):
    """A live strategy whose run is flat; its venue orders can fill at any time."""
    return _ledger_rig(monkeypatch, runtime_db, request.param)


@pytest.fixture(params=ALL_LEGS, ids="-".join)
def ledger(request, monkeypatch, runtime_db):
    return _ledger_rig(monkeypatch, runtime_db, request.param)


def _clean(rig):
    return not rig.warnings("warning", "error") and not rig.notices and not rig.blocked


def test_order_filled_between_two_runs_gets_its_own_stop(late):
    order = late.order()
    late.restart()
    late.fill(order)
    assert late.run([100.0, *late.ticks(10)]) == late.exits_at(10)
    assert _clean(late)


def test_fill_not_seen_by_the_stopping_run_gets_its_own_stop(ledger):
    ledger.fill(ledger.order())
    ledger.restart()
    assert ledger.run([100.0, *ledger.ticks(10)]) == ledger.exits_at(10)
    assert _clean(ledger)


def test_order_filled_after_the_new_run_started_flat_gets_its_own_stop(late):
    order = late.order()
    late.restart()
    assert late.run([100.0, 100.0, lambda: late.fill(order), 100.0, *late.ticks(10)]) == late.exits_at(10)
    assert _clean(late)


def test_a_late_stop_survives_another_process_restart(late):
    order = late.order()
    late.restart()
    assert late.run([100.0, lambda: late.fill(order), 100.0]) == []
    assert late.run(late.ticks(10)) == late.exits_at(10)
    assert _clean(late)


def test_fill_reported_under_the_new_run_is_traced_to_its_order(late):
    order = late.order()
    late.restart()
    assert late.run([100.0]) == []
    assert late.run([lambda: late.fill(order, run=late.run_id), 100.0, *late.ticks(10)]) == late.exits_at(10)
    assert _clean(late)


def test_partial_repeated_and_out_of_order_reports_keep_one_stop(late):
    order = late.order(3.0)
    late.restart()
    late.fill(order, 1.0, status="sent")

    def second():
        late.fill(order, 2.0, 100.5, status="sent")
        late.fill(order, 1.0, status="sent")  # the first report again, after the second
        late.fill(order, 2.0, 100.5, status="sent")

    ticks = [100.0, second, 100.0, lambda: late.fill(order, 3.0, 100.25), 100.0]
    assert late.run([*ticks, *late.ticks(10)]) == late.exits_at(10)
    assert next(iter(late.position.values()))["amount"] == 3.0
    assert _clean(late)


def test_spot_fee_taken_from_the_coin_does_not_hide_the_stop(monkeypatch, runtime_db):
    rig = _ledger_rig(monkeypatch, runtime_db, ("live", "spot", "long"))
    first, second = rig.order(), rig.order(action="add", distance=None)
    rig.restart()
    rig.fill(first, fees={"BTC": 0.001})
    rig.fill(second, action="add", fees={"BTC": 0.001})
    assert rig.run([100.0, *rig.ticks(10)]) == rig.exits_at(10)
    assert _clean(rig)


def test_add_order_filled_across_a_restart_brings_its_own_stop(ledger):
    first = ledger.order()
    ledger.run([lambda: ledger.fill(first), 100.0, 100.0])
    ledger.fill(ledger.order(action="add", distance=5.0), action="add")
    ledger.restart()
    assert ledger.run([100.0, *ledger.ticks(5)]) == ledger.exits_at(5)
    assert _clean(ledger)


def test_position_reduced_across_a_restart_keeps_its_stop(ledger):
    first = ledger.order()
    ledger.run([lambda: ledger.fill(first), 100.0, 100.0])
    ledger.fill(ledger.order(0.4, action="reduce", distance=None), 0.4, action="reduce")
    ledger.restart()
    assert ledger.run([100.0, *ledger.ticks(10)]) == ledger.exits_at(10)
    assert _clean(ledger)


def test_reopened_position_gets_the_new_stop_not_the_old_one(ledger):
    first = ledger.order()
    ledger.run([lambda: ledger.fill(first), 100.0, 100.0])
    ledger.fill(ledger.order(action="close", distance=None), action="close")
    ledger.fill(ledger.order(2.0, distance=20.0), 2.0)
    ledger.restart()
    assert ledger.run([100.0, *ledger.ticks(10), *ledger.ticks(20)]) == ledger.exits_at(20)
    assert _clean(ledger)


def test_reopened_without_protection_does_not_inherit_the_old_stop(ledger):
    first = ledger.order()
    ledger.run([lambda: ledger.fill(first), 100.0, 100.0])
    ledger.fill(ledger.order(action="close", distance=None), action="close")
    ledger.fill(ledger.order(2.0, distance=None), 2.0)
    ledger.restart()
    assert ledger.run([100.0, *ledger.ticks(10)]) == []
    assert _clean(ledger)


def test_lost_order_pauses_entries_and_tells_the_owner_without_closing(late):
    order = late.order()
    late.restart()
    late.fill(order)
    late.query("DELETE FROM pending_orders")
    assert late.run([100.0, 100.0, *late.ticks(10)]) == []
    assert late.blocked and late.position
    assert late.notices == [(late.run_id, [late.KEY])]
    assert len(late.warnings("error")) == 1

    # A process restart must not forget the pause.
    assert late.run([100.0, 100.0]) == [] and late.blocked
    late.query("DELETE FROM qd_strategy_positions")
    late.run([100.0, 100.0])
    assert not late.blocked


def test_stop_on_the_wrong_side_of_a_late_fill_is_not_silently_ignored(late):
    order = late.order()
    late.restart()
    late.fill(order, average=late.stop_price(12))
    assert late.run([late.stop_price(12)] * 3) == []
    assert late.blocked and len(late.notices) == 1

    # Neither a smaller position, a process restart nor a new run makes the stop known.
    reduce = late.order(0.4, action="reduce", distance=None)
    assert late.run([late.stop_price(12), lambda: late.fill(reduce, 0.4, action="reduce")] + [late.stop_price(12)] * 2) == []
    assert late.blocked
    assert late.run([late.stop_price(12)] * 2) == [] and late.blocked
    late.restart()
    assert late.run([late.stop_price(12)] * 2) == [] and late.blocked


def test_owner_is_told_once_per_run_through_the_configured_channels(monkeypatch, runtime_db):
    from app.services import signal_notifier, strategy_lifecycle

    sent = []
    monkeypatch.setattr("app.services.portfolio_monitor_notifications.resolve_notification_delivery",
                        lambda _uid, config: config)
    monkeypatch.setattr(signal_notifier.SignalNotifier, "_deliver_channels",
                        lambda _self, **values: sent.append(values) or {"browser": {"ok": True}})
    strategy = {"user_id": 1, "strategy_name": "Demo", "notification_config": {"channels": ["email"]}}
    for run, legs in ((4360, ["A"]), (4360, ["A"]), (4360, ["A", "B"]), (4361, ["A"])):
        strategy_lifecycle.notify_unknown_protection(1324, strategy, run, dict.fromkeys(legs, "unknown"))
    assert [item["payload"]["legs"] for item in sent] == [["A"], ["B"], ["A"]]
    assert sent[0]["channels"] == ["browser", "email"]


class GatewayLedgerRig(LedgerRig):
    """Real runtime loop + real StrategyV2OrderGateway + real fill accounting on PostgreSQL."""

    SOURCE = """
def initialize(context):
    g.symbol = "%s"
    context.set_universe([g.symbol])
    context.subscribe(frequency="15m")
    context.set_metadata(direction_mode="one_way")

def handle_data(context, data):
    if context.params.get("close_now") and abs(get_position(g.symbol).amount) > 0:
        order_target_percent(g.symbol, 0.0, reason="signal_exit")
"""

    def run(self, prices, *, close_now=False, handoff=True):
        from unittest.mock import Mock

        import pandas as pd

        from app.services import trading_executor as rt, virtual_trading

        executor, ticks, price = self.executor(), iter(prices), [100.0]
        if close_now:
            self.query("DELETE FROM strategy_runtime_state WHERE strategy_id = %s", (self.SID,))
        end = pd.Timestamp.now(tz="UTC").tz_localize(None).floor("15min") - pd.Timedelta("15min")
        frame = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1.0},
                             index=pd.date_range(end=end, periods=50, freq="15min"))
        member = {"key": self.KEY, "market": "Crypto", "symbol": "BTC/USDT",
                  "market_type": self.market, "exchange_id": "binance"}
        strategy = {
            "id": self.SID, "user_id": 1, "status": "running", "execution_mode": self.mode,
            "market_type": self.market, "initial_capital": 100000, "desired_runtime_epoch": self.epoch,
            "direction_mode": "one_way",
            "trading_config": {"params": {"close_now": close_now}, **getattr(self, "trading_config_extra", {})},
        }

        def running(*_args):
            price[0] = next(ticks, None)
            while callable(price[0]):
                price[0]()
                price[0] = next(ticks, None)
            self.blocked = bool(getattr(executor, "_unknown_protection", {}).get(self.SID))
            return price[0] is not None

        def quote(*_args, **_kwargs):
            return {self.KEY: price[0] or 100.0}

        self.patch.setenv("SHARED_PUBLIC_MARKET_FEED_ENABLED", "0")
        self.patch.setattr("app.services.pending_orders.wakeup.notify_order_enqueued", lambda *_a, **_k: None)
        self.patch.setattr(rt.StrategyV2BacktestService, "resolve_candidates", lambda *a, **k: ([dict(member)], 0))
        self.patch.setattr(rt.StrategyV2BacktestService, "fetch_frequency_frames",
                           Mock(return_value=({"15m": {self.KEY: frame}}, [])))
        self.patch.setattr(rt, "persist_cancellations", Mock())
        self.patch.setattr(virtual_trading, "reconcile_virtual_tick", Mock(return_value=False))
        self.patch.setattr("app.services.live_trading.records.mark_live_positions", Mock())
        for name, value in {
            "_load_strategy": lambda _sid: strategy, "_load_source": lambda _s: (1, self.SOURCE),
            "_load_schedule_timezone": lambda _uid: "UTC", "_live_prices": quote, "_execution_account_prices": quote,
            "_positions_by_symbol": lambda *a, **k: self.position or {},
            "_calculate_current_equity": lambda *a, **k: 100000.0, "_register_event_subscriptions": lambda *a: None,
            "_heartbeat": Mock(), "_is_strategy_running": running,
            "_mark_stopped": lambda *a, **k: self.stopped.append(a),
        }.items():
            self.patch.setattr(executor, name, value)
        if handoff:
            executor._runtime_handoff_ids.add(self.SID)
        try:
            for _delay in executor._run_strategy_loop(self.SID):
                pass
        finally:
            executor.close()
        return self.exit_orders()

    def exit_orders(self):
        return self.query(
            """SELECT id, signal_type, amount, filled, status, order_intent_id
               FROM pending_orders
               WHERE strategy_id = %s AND signal_type IN (%s, %s)
               ORDER BY id""",
            (self.SID, f"close_{self.side}", f"reduce_{self.side}"),
        )

    def settle_exit(self, order_id, *, price=None, post_fill=True):
        """Run the real worker _mark_sent(final_filled=True) and persist_strategy_fill sequence."""
        from app.services.pending_order_worker import PendingOrderWorker

        row = self.query("SELECT * FROM pending_orders WHERE id = %s", (order_id,))[0]
        qty = float(row["amount"])
        fill_price = float(price if price is not None else self.stop_price(10.1))
        worker = PendingOrderWorker.__new__(PendingOrderWorker)
        worker._register_pending_order_binding = lambda **_kw: None
        worker._mark_sent(
            order_id=order_id, note="live_order_sent", exchange_id="binance",
            exchange_order_id=f"ex-{order_id}", exchange_response_json="{}",
            filled=qty, avg_price=fill_price, executed_at=1, final_filled=True,
            client_order_id=f"cid-{order_id}",
        )
        if post_fill:
            self.post_exit_fill(order_id, price=fill_price)

    def post_exit_fill(self, order_id, *, price=None):
        from app.services.pending_orders.fill_records import persist_strategy_fill

        row = self.query("SELECT * FROM pending_orders WHERE id = %s", (order_id,))[0]
        qty = float(row["amount"])
        fill_price = float(price if price is not None else self.stop_price(10.1))
        persist_strategy_fill(
            strategy_id=self.SID, symbol="BTC/USDT", signal_type=row["signal_type"],
            filled=qty, avg_price=fill_price, cumulative_filled=qty,
            cumulative_average_price=fill_price, cumulative_fees={},
            exchange_config={"exchange_id": "binance"}, market_type=self.market,
            order_id=order_id, strategy_run_id=row["strategy_run_id"],
            order_intent_id=row["order_intent_id"],
        )


@pytest.fixture(params=LIVE_LEGS, ids="-".join)
def live_gateway_rig(request, monkeypatch, runtime_db):
    rig = GatewayLedgerRig(monkeypatch, runtime_db[0], *request.param)
    assert rig.run([100.0]) == [] and _clean(rig), rig.logs
    return rig


def test_partial_entry_stop_loss_fires_while_resting_and_cancels_cleanly(live_gateway_rig):
    rig = live_gateway_rig
    entry_id = rig.order(3.0, distance=10.0)
    rig.fill(entry_id, 1.0, status="sent")

    # Stop triggers immediately while entry remains open; repeated stop ticks must not duplicate.
    exits = rig.run([100.0, rig.stop_price(10.1), rig.stop_price(10.2), rig.stop_price(10.3)])
    assert len(exits) == 1
    assert exits[0]["signal_type"] == f"close_{rig.side}"
    assert float(exits[0]["amount"]) == pytest.approx(1.0)
    assert rig.query("SELECT status FROM pending_orders WHERE id = %s", (entry_id,))[0]["status"] == "sent"

    # Exit fills and the resting remainder of the entry is cancelled: flat with exact 1.0 closed.
    rig.settle_exit(exits[0]["id"])
    rig.query("UPDATE pending_orders SET status = 'cancelled' WHERE id = %s", (entry_id,))
    exits = rig.run([rig.stop_price(10.4), rig.stop_price(10.5)])
    assert len(exits) == 1
    assert rig.position == {}
    assert _clean(rig)


def test_partial_entry_subsequent_fill_after_stop_close_gets_stopped_too(live_gateway_rig):
    rig = live_gateway_rig
    entry_id = rig.order(3.0, distance=10.0)
    rig.fill(entry_id, 1.0, status="sent")

    first = rig.run([100.0, rig.stop_price(10.1)])
    assert len(first) == 1 and float(first[0]["amount"]) == pytest.approx(1.0)
    rig.settle_exit(first[0]["id"])
    assert len(rig.run([rig.stop_price(10.1)])) == 1 and rig.position == {}

    # Remaining 2.0 fills later while price is still beyond the stop: traced to E1 and stopped out.
    rig.fill(entry_id, 3.0, status="filled")
    exits = rig.run([100.0, rig.stop_price(10.2)])
    assert len(exits) == 2
    assert [float(row["amount"]) for row in exits] == [pytest.approx(1.0), pytest.approx(2.0)]
    rig.settle_exit(exits[1]["id"])
    assert rig.position == {}
    assert _clean(rig)


def test_partial_entry_fill_during_inflight_stop_closes_exact_remainder_without_duplicate(live_gateway_rig):
    rig = live_gateway_rig
    entry_id = rig.order(3.0, distance=10.0)
    rig.fill(entry_id, 1.0, status="sent")

    # 1) First stop fires for 1.0 while entry is still resting.
    first = rig.run([100.0, rig.stop_price(10.1)])
    assert len(first) == 1 and float(first[0]["amount"]) == pytest.approx(1.0)
    first_exit_id = first[0]["id"]

    # 2) While first stop is still in flight, entry fills 0.5 more (pos=1.5). No duplicate exit!
    rig.fill(entry_id, 1.5, status="sent")
    during = rig.run([rig.stop_price(10.2), rig.stop_price(10.3)])
    assert len(during) == 1

    # 3) Worker marks first stop filled before persist_strategy_fill commits: still no duplicate!
    rig.settle_exit(first_exit_id, post_fill=False)
    unposted = rig.run([rig.stop_price(10.3)])
    assert len(unposted) == 1

    # 4) persist_strategy_fill commits (pos=0.5) without downgrading intent status; second stop fires for 0.5!
    rig.post_exit_fill(first_exit_id)
    intent_status = rig.query(
        "SELECT status FROM strategy_order_intents WHERE id = %s",
        (first[0]["order_intent_id"],),
    )[0]["status"]
    assert intent_status == "filled"

    exits = rig.run([rig.stop_price(10.4), rig.stop_price(10.5)])
    assert len(exits) == 2
    assert [float(row["amount"]) for row in exits] == [pytest.approx(1.0), pytest.approx(0.5)]
    rig.settle_exit(exits[1]["id"])
    assert rig.position == {}
    assert _clean(rig)


def test_normal_strategy_close_proceeds_while_partial_entry_rests(live_gateway_rig):
    rig = live_gateway_rig
    entry_id = rig.order(3.0, distance=None)
    rig.fill(entry_id, 1.0, status="sent")

    exits = rig.run([100.0, 100.0], close_now=True)
    assert len(exits) == 1
    assert exits[0]["signal_type"] == f"close_{rig.side}"
    assert float(exits[0]["amount"]) == pytest.approx(1.0)
    assert rig.query("SELECT status FROM pending_orders WHERE id = %s", (entry_id,))[0]["status"] == "sent"
    assert _clean(rig)


def test_spot_partial_entry_with_base_fee_stops_exact_owned_quantity(monkeypatch, runtime_db):
    rig = GatewayLedgerRig(monkeypatch, runtime_db[0], "live", "spot", "long")
    assert rig.run([100.0]) == [] and _clean(rig), rig.logs
    entry_id = rig.order(3.0, distance=10.0)
    rig.fill(entry_id, 1.0, status="sent", fees={"BTC": 0.001})

    first = rig.run([100.0, rig.stop_price(10.1)])
    assert len(first) == 1 and float(first[0]["amount"]) == pytest.approx(0.999)
    rig.settle_exit(first[0]["id"])
    assert len(rig.run([rig.stop_price(10.1)])) == 1 and rig.position == {}

    rig.fill(entry_id, 3.0, status="filled", fees={"BTC": 0.003})
    exits = rig.run([100.0, rig.stop_price(10.2)])
    assert len(exits) == 2
    assert [float(row["amount"]) for row in exits] == [pytest.approx(0.999), pytest.approx(1.998)]
    rig.settle_exit(exits[1]["id"])
    assert rig.position == {}
    assert _clean(rig)


def _fake_native_stop_venue(monkeypatch):
    """In-memory exchange simulator for native_stop_sync tests; never touches a real exchange."""
    from app.services.live_trading import native_stop_sync as mod
    from app.services.live_trading.base import LiveTradingError
    from app.services.live_trading.native_protection import NativeProtectionOrderSnapshot

    state = {
        "next_id": 1,
        "open_orders": {},
        "placed": [],
        "cancelled": [],
        "list_calls": 0,
        "list_error": None,
        "place_error": None,
        "cancel_error": None,
        "logs": [],
        "notifications": [],
        "missing_notifications": [],
        "recovered_notifications": [],
    }

    def fake_list(_client, *, symbol, market_type="swap", **_kw):
        state["list_calls"] += 1
        if state["list_error"] is not None:
            raise state["list_error"]
        norm_sym = str(symbol or "").strip().upper()
        norm_mt = str(market_type or "swap").strip().lower()
        orders = tuple(
            {"order_id": rec["order_id"], "client_order_id": rec["client_order_id"], "status": "new"}
            for rec in state["open_orders"].values()
            if str(rec["symbol"]).strip().upper() == norm_sym and str(rec["market_type"]).strip().lower() == norm_mt
        )
        return NativeProtectionOrderSnapshot(supported=True, orders=orders)

    def fake_place(_client, req):
        if state["place_error"] is not None:
            raise state["place_error"]
        oid = f"nsl-{state['next_id']}"
        state["next_id"] += 1
        rec = {
            "order_id": oid,
            "client_order_id": req.client_order_id,
            "symbol": req.symbol,
            "market_type": req.market_type,
            "pos_side": req.pos_side,
            "quantity": req.quantity,
            "stop_price": req.stop_loss_price,
        }
        state["open_orders"][oid] = rec
        state["placed"].append(rec)
        return [{
            "orderId": oid,
            "_qd_protection": {
                "role": "stop_loss",
                "identifiers": [
                    {"type": "algo_id", "value": oid},
                    {"type": "algo_client_id", "value": req.client_order_id},
                ],
            },
        }]

    def fake_cancel(_client, *, symbol, market_type="swap", order_id="", client_order_id="", **_kw):
        if state["cancel_error"] is not None:
            raise state["cancel_error"]
        if order_id not in state["open_orders"]:
            raise LiveTradingError('Binance HTTP 400 {"code":-2011,"msg":"Unknown order sent."}')
        removed = state["open_orders"].pop(order_id)
        state["cancelled"].append(removed)
        return {"status": "CANCELED", "orderId": order_id}

    monkeypatch.setattr(mod, "list_active_native_protection_orders", fake_list)
    monkeypatch.setattr(mod, "place_native_protection_orders", fake_place)
    monkeypatch.setattr(mod, "cancel_native_protection_order", fake_cancel)
    monkeypatch.setattr(mod, "_resolve_live_client", lambda *_a, **_k: (object(), {"exchange_id": "binance"}))
    monkeypatch.setattr(mod, "append_strategy_log", lambda _sid, level, msg: state["logs"].append((level, msg)))
    monkeypatch.setattr(mod, "_notify_failure", lambda _row, **kw: state["notifications"].append(kw))
    monkeypatch.setattr(mod, "_notify_missing", lambda _row, **kw: state["missing_notifications"].append(kw))
    monkeypatch.setattr(mod, "_notify_recovered", lambda _row, **kw: state["recovered_notifications"].append(kw))
    return state


def test_native_stop_sync_full_lifecycle_partial_scale_trailing_reduce_and_close(live_gateway_rig, monkeypatch):
    import json

    from app.services.live_trading.native_stop_sync import (
        load_native_stop_state,
        sync_native_stop_after_live_fill,
        sync_running_strategies_native_stops,
    )

    rig = live_gateway_rig
    rig.query(
        """UPDATE qd_strategies_trading
           SET status = 'running', exchange_config = %s, trading_config = %s
           WHERE id = %s""",
        (json.dumps({"exchange_id": "binance", "credential_id": 1}),
         json.dumps({"exchange_id": "binance", "credential_id": 1}), rig.SID),
    )
    venue = _fake_native_stop_venue(monkeypatch)

    # 1) Partial entry fill (1.0 of 3.0) -> places native stop for exact filled qty 1.0 + binds IDs.
    entry_id = rig.order(3.0, distance=10.0)
    rig.fill(entry_id, 1.0, status="sent")
    payload = {"protection": {"stop_loss_price": rig.stop_price(10.0)}}
    res1 = sync_native_stop_after_live_fill(
        strategy_id=rig.SID, client=object(), payload=payload, symbol="BTC/USDT",
        signal_type=f"open_{rig.side}", exchange_config={"exchange_id": "binance", "credential_id": 1},
        market_type=rig.market, order_id=entry_id, run_id=rig.run_id,
    )
    assert len(res1["placed"]) == 1 and len(venue["open_orders"]) == 1
    assert venue["placed"][-1]["quantity"] == pytest.approx(1.0)
    assert venue["placed"][-1]["stop_price"] == pytest.approx(rig.stop_price(10.0))
    bound = rig.query(
        """SELECT i.identifier_value, i.role
           FROM qd_live_order_binding_identifiers i
           JOIN qd_live_order_bindings b ON b.id = i.binding_id
           WHERE b.pending_order_id = %s AND i.role = 'stop_loss'""",
        (entry_id,),
    )
    assert any(row["identifier_value"] == "nsl-1" for row in bound)

    # 2) Second partial fill (+1.5 -> total 2.5) -> cancels nsl-1, places ONE stop nsl-2 for 2.5.
    rig.fill(entry_id, 2.5, status="sent")
    res2 = sync_native_stop_after_live_fill(
        strategy_id=rig.SID, client=object(), payload=payload, symbol="BTC/USDT",
        signal_type=f"open_{rig.side}", exchange_config={"exchange_id": "binance", "credential_id": 1},
        market_type=rig.market, order_id=entry_id, run_id=rig.run_id,
    )
    assert len(res2["updated"]) == 1 and len(venue["open_orders"]) == 1
    assert [c["order_id"] for c in venue["cancelled"]] == ["nsl-1"]
    assert venue["placed"][-1]["quantity"] == pytest.approx(2.5)

    # 3) Idempotent repeat sync with no change -> zero extra exchange calls.
    placed_before = len(venue["placed"])
    assert sync_running_strategies_native_stops() == 0
    assert len(venue["placed"]) == placed_before

    # 4) Trailing stop tightens in strategy_v2_session -> cancels old stop and updates trigger price.
    new_stop = rig.stop_price(4.0)
    session_state = {
        "version": 3,
        "protection": {
            "specs": {rig.KEY: {"stop_loss_price": rig.stop_price(10.0), "trailing_stop_pct": 0.04, "trailing_activation_pct": 0.05}},
            "states": {rig.KEY: {
                "symbol": rig.KEY, "side": rig.side, "entry_price": 100.0,
                "spec": {"stop_loss_price": rig.stop_price(10.0), "trailing_stop_pct": 0.04, "trailing_activation_pct": 0.05},
                "opened_at": "2026-01-01T00:00:00+00:00",
                "highest_price": 100.0 / 0.96 * (new_stop / 100.0) if rig.side == "long" else 100.0,
                "lowest_price": 100.0 if rig.side == "long" else new_stop / 1.04,
                "trailing_active": True, "disabled_reasons": [],
            }},
        },
    }
    rig.query(
        """INSERT INTO strategy_runtime_state (strategy_run_id, strategy_id, state_key, state_json)
           VALUES (%s, %s, 'strategy_v2_session', %s::jsonb)
           ON CONFLICT (strategy_run_id, strategy_id, state_key)
           DO UPDATE SET state_json = EXCLUDED.state_json, updated_at = NOW()""",
        (rig.run_id, rig.SID, json.dumps(session_state)),
    )
    assert sync_running_strategies_native_stops() == 1
    assert len(venue["open_orders"]) == 1
    assert venue["placed"][-1]["quantity"] == pytest.approx(2.5)
    assert venue["placed"][-1]["stop_price"] == pytest.approx(new_stop, rel=1e-4)

    # 5) Partial reduce (-1.0 -> 1.5) -> replaces stop with 1.5 qty.
    reduce_id = rig.order(1.0, action="reduce", distance=None)
    rig.fill(reduce_id, 1.0, action="reduce")
    assert sync_running_strategies_native_stops() == 1
    assert len(venue["open_orders"]) == 1
    assert venue["placed"][-1]["quantity"] == pytest.approx(1.5)

    # 6) Native stop fills & flattens position (already gone on venue) -> idempotent cleanup, zero naked orders.
    close_id = rig.order(1.5, action="close", distance=None)
    rig.fill(close_id, 1.5, action="close")
    venue["open_orders"].clear()  # Simulate venue auto-closing / stop filling before cancel arrives.
    assert sync_running_strategies_native_stops() == 1
    persisted = load_native_stop_state(rig.SID)
    assert persisted["legs"] == {} and persisted["failed_legs"] == {}


def test_native_stop_sync_restart_recovery_and_no_duplicate(live_gateway_rig, monkeypatch):
    import json

    from app.services.live_trading.native_stop_sync import (
        load_native_stop_state,
        sync_running_strategies_native_stops,
    )

    rig = live_gateway_rig
    rig.query(
        """UPDATE qd_strategies_trading
           SET status = 'running', exchange_config = %s, trading_config = %s
           WHERE id = %s""",
        (json.dumps({"exchange_id": "binance", "credential_id": 1}),
         json.dumps({"exchange_id": "binance", "credential_id": 1}), rig.SID),
    )
    venue = _fake_native_stop_venue(monkeypatch)

    # Late fill arrives across a restart before any native stop was placed; PR 5 restores session stop.
    entry_id = rig.order(2.0, distance=10.0)
    rig.restart()
    rig.fill(entry_id, 2.0)
    assert rig.run([100.0, 100.0]) == []

    # Trading worker sync places native stop for exact recovered position.
    assert sync_running_strategies_native_stops() == 1
    assert len(venue["open_orders"]) == 1
    assert venue["placed"][-1]["quantity"] == pytest.approx(2.0)
    assert venue["placed"][-1]["stop_price"] == pytest.approx(rig.stop_price(10.0))

    # Another restart/new run with the same open position must NOT duplicate the active native stop.
    rig.restart()
    assert rig.run([100.0, 100.0]) == []
    assert sync_running_strategies_native_stops() == 0
    assert len(venue["placed"]) == 1 and len(venue["open_orders"]) == 1
    assert load_native_stop_state(rig.SID)["failed_legs"] == {}


def test_native_stop_sync_failure_logs_notifies_blocks_entries_and_recovers(live_gateway_rig, monkeypatch):
    import json

    from app.services.live_trading.base import LiveTradingError
    from app.services.live_trading.native_stop_sync import (
        has_native_stop_failure,
        sync_strategy_native_stops,
    )
    from app.services.strategy_v2.live_execution import LiveOrderRequest, StrategyV2OrderGateway

    rig = live_gateway_rig
    rig.query(
        """UPDATE qd_strategies_trading
           SET status = 'running', exchange_config = %s, trading_config = %s
           WHERE id = %s""",
        (json.dumps({"exchange_id": "binance", "credential_id": 1}),
         json.dumps({"exchange_id": "binance", "credential_id": 1}), rig.SID),
    )
    venue = _fake_native_stop_venue(monkeypatch)
    venue["place_error"] = LiveTradingError("binance_http_500_unavailable")

    entry_id = rig.order(1.0, distance=10.0)
    rig.fill(entry_id, 1.0)
    assert rig.run([100.0, 100.0]) == []

    # 1) Placement failure: must log error, notify owner, persist failure, and block new live entries/adds.
    res = sync_strategy_native_stops(rig.SID, force_retry=True)
    assert len(res["failed"]) == 1
    assert any(level == "error" and "binance_http_500_unavailable" in msg for level, msg in venue["logs"])
    assert len(venue["notifications"]) == 1 and venue["notifications"][0]["operation"] == "place"
    assert has_native_stop_failure(rig.SID, symbol="BTC/USDT", market_type=rig.market, pos_side=rig.side)

    gateway = StrategyV2OrderGateway()
    add_req = LiveOrderRequest(
        strategy_id=rig.SID, strategy_run_id=rig.run_id, user_id=1, symbol="BTC/USDT",
        action=f"add_{rig.side}", quantity=1.0, reference_price=100.0, signal_timestamp=1000,
        market_type=rig.market, execution_mode="live", exchange_id="binance", credential_id=1,
    )
    close_req = LiveOrderRequest(
        strategy_id=rig.SID, strategy_run_id=rig.run_id, user_id=1, symbol="BTC/USDT",
        action=f"close_{rig.side}", quantity=1.0, reference_price=100.0, signal_timestamp=1001,
        market_type=rig.market, execution_mode="live", exchange_id="binance", credential_id=1,
    )
    assert gateway.submit(add_req) is None
    assert gateway.submit(close_req) is not None  # Exits are never blocked.

    # 2) Exchange recovers -> native stop succeeds, clears failure, and resumes entries.
    venue["place_error"] = None
    res_ok = sync_strategy_native_stops(rig.SID, force_retry=True)
    assert len(res_ok["placed"]) == 1 and len(venue["open_orders"]) == 1
    assert has_native_stop_failure(rig.SID) is None
    assert gateway.submit(LiveOrderRequest(
        strategy_id=rig.SID, strategy_run_id=rig.run_id, user_id=1, symbol="BTC/USDT",
        action=f"add_{rig.side}", quantity=1.0, reference_price=100.0, signal_timestamp=1002,
        market_type=rig.market, execution_mode="live", exchange_id="binance", credential_id=1,
    )) is not None

    # 3) Replace-cancel failure on qty change -> aborts replacement without duplicate order and blocks adds.
    rig.fill(rig.order(0.5, action="add", distance=10.0), 0.5, action="add")
    venue["cancel_error"] = LiveTradingError("network_timeout_during_cancel")
    res_cancel_fail = sync_strategy_native_stops(rig.SID, force_retry=True)
    assert len(res_cancel_fail["failed"]) == 1
    assert len(venue["open_orders"]) == 1  # No duplicate stop placed!
    assert has_native_stop_failure(rig.SID) is not None
    assert len(venue["notifications"]) == 2 and venue["notifications"][1]["operation"] == "replace_cancel"


def test_native_stop_sync_detects_external_cancel_alerts_rearms_and_blocks_on_failure(
    live_gateway_rig, monkeypatch,
):
    import json

    from app.services.live_trading import native_stop_sync as mod
    from app.services.live_trading.base import LiveTradingError
    from app.services.live_trading.native_stop_sync import (
        has_native_stop_failure,
        load_native_stop_state,
        sync_native_stop_after_live_fill,
        sync_running_strategies_native_stops,
    )
    from app.services.strategy_v2.live_execution import LiveOrderRequest, StrategyV2OrderGateway

    rig = live_gateway_rig
    rig.query(
        """UPDATE qd_strategies_trading
           SET status = 'running', exchange_config = %s, trading_config = %s
           WHERE id = %s""",
        (json.dumps({"exchange_id": "binance", "credential_id": 1}),
         json.dumps({"exchange_id": "binance", "credential_id": 1}), rig.SID),
    )
    monkeypatch.setenv("NATIVE_STOP_VERIFY_INTERVAL_SEC", "30")
    clock = [10_000.0]
    monkeypatch.setattr(mod.time, "time", lambda: clock[0])
    venue = _fake_native_stop_venue(monkeypatch)

    entry_id = rig.order(2.0, distance=10.0)
    rig.fill(entry_id, 2.0)
    payload = {"protection": {"stop_loss_price": rig.stop_price(10.0)}}
    res1 = sync_native_stop_after_live_fill(
        strategy_id=rig.SID, client=object(), payload=payload, symbol="BTC/USDT",
        signal_type=f"open_{rig.side}", exchange_config={"exchange_id": "binance", "credential_id": 1},
        market_type=rig.market, order_id=entry_id, run_id=rig.run_id,
    )
    leg_key = f"BTC/USDT|{rig.market}|{rig.side}"
    assert res1["placed"] == [leg_key] and len(venue["open_orders"]) == 1

    # 1) Within throttle interval -> no exchange liveness query.
    clock[0] += 10.0
    assert sync_running_strategies_native_stops() == 0
    assert venue["list_calls"] == 0

    # 2) After 30s with stop still active on exchange -> 1 query, no-op, verified_at persisted.
    clock[0] += 25.0
    assert sync_running_strategies_native_stops() == 0
    assert venue["list_calls"] == 1
    assert len(venue["placed"]) == 1 and venue["missing_notifications"] == []
    assert load_native_stop_state(rig.SID)["legs"][leg_key]["verified_at"] == pytest.approx(clock[0])

    # 3) Transient liveness query error -> never misjudged as cancelled, zero duplicates.
    clock[0] += 35.0
    venue["list_error"] = LiveTradingError("Binance HTTP 429 too many requests")
    assert sync_running_strategies_native_stops() == 0
    assert venue["list_calls"] == 2 and len(venue["placed"]) == 1
    assert load_native_stop_state(rig.SID)["legs"][leg_key]["verify_failures"] == 1
    assert has_native_stop_failure(rig.SID) is None
    venue["list_error"] = None

    # 4) External manual cancel on exchange while position stays open -> alert + auto re-arm!
    venue["open_orders"].clear()
    clock[0] += 35.0
    assert sync_running_strategies_native_stops() == 1
    assert len(venue["placed"]) == 2 and len(venue["open_orders"]) == 1
    assert venue["placed"][-1]["quantity"] == pytest.approx(2.0)
    assert venue["placed"][-1]["stop_price"] == pytest.approx(rig.stop_price(10.0))
    assert len(venue["missing_notifications"]) == 1 and venue["missing_notifications"][0]["order_id"] == "nsl-1"
    assert len(venue["recovered_notifications"]) == 1 and venue["recovered_notifications"][0]["order_id"] == "nsl-2"
    persisted = load_native_stop_state(rig.SID)
    assert persisted["legs"][leg_key]["order_id"] == "nsl-2"
    assert persisted["legs"][leg_key]["revision"] == 2
    assert persisted["failed_legs"] == {}

    # 5) External cancel again when re-arm placement fails -> persists failed_legs, blocks adds, keeps exits open!
    venue["open_orders"].clear()
    venue["place_error"] = LiveTradingError("binance_algo_temporarily_unavailable")
    clock[0] += 35.0
    assert sync_running_strategies_native_stops() == 1
    assert len(venue["missing_notifications"]) == 2
    assert len(venue["notifications"]) == 1 and venue["notifications"][0]["operation"] == "rearm"
    assert has_native_stop_failure(rig.SID, symbol="BTC/USDT", market_type=rig.market, pos_side=rig.side)

    gateway = StrategyV2OrderGateway()
    add_req = LiveOrderRequest(
        strategy_id=rig.SID, strategy_run_id=rig.run_id, user_id=1, symbol="BTC/USDT",
        action=f"add_{rig.side}", quantity=1.0, reference_price=100.0, signal_timestamp=2000,
        market_type=rig.market, execution_mode="live", exchange_id="binance", credential_id=1,
    )
    close_req = LiveOrderRequest(
        strategy_id=rig.SID, strategy_run_id=rig.run_id, user_id=1, symbol="BTC/USDT",
        action=f"close_{rig.side}", quantity=2.0, reference_price=100.0, signal_timestamp=2001,
        market_type=rig.market, execution_mode="live", exchange_id="binance", credential_id=1,
    )
    assert gateway.submit(add_req) is None
    assert gateway.submit(close_req) is not None

    # 6) Venue recovers -> retry after backoff succeeds, clears failed_legs, resumes entries.
    venue["place_error"] = None
    clock[0] += 20.0
    assert sync_running_strategies_native_stops() == 1
    assert has_native_stop_failure(rig.SID) is None
    assert load_native_stop_state(rig.SID)["legs"][leg_key]["order_id"] == "nsl-3"
    assert gateway.submit(LiveOrderRequest(
        strategy_id=rig.SID, strategy_run_id=rig.run_id, user_id=1, symbol="BTC/USDT",
        action=f"add_{rig.side}", quantity=1.0, reference_price=100.0, signal_timestamp=2002,
        market_type=rig.market, execution_mode="live", exchange_id="binance", credential_id=1,
    )) is not None


def test_binance_spot_native_stop_releases_locked_balance_before_sell_and_rearms_remainder(monkeypatch, runtime_db):
    import json
    from decimal import Decimal
    from unittest.mock import Mock

    from app.services.live_trading.binance_spot import BinanceSpotClient
    from app.services.live_trading.native_stop_sync import (
        load_native_stop_state,
        release_locking_spot_native_stop,
        sync_native_stop_after_live_fill,
    )

    rig = GatewayLedgerRig(monkeypatch, runtime_db[0], "live", "spot", "long")
    assert rig.run([100.0]) == [] and _clean(rig)
    rig.query(
        """UPDATE qd_strategies_trading
           SET status = 'running', exchange_config = %s, trading_config = %s
           WHERE id = %s""",
        (json.dumps({"exchange_id": "binance", "credential_id": 1}),
         json.dumps({"exchange_id": "binance", "credential_id": 1}), rig.SID),
    )

    client = BinanceSpotClient(api_key="k", secret_key="s")
    client._normalize_quantity = Mock(side_effect=lambda *, symbol, quantity, for_market: (Decimal(f"{quantity:.4f}"), 4))
    client._normalize_price = Mock(side_effect=lambda *, symbol, price: Decimal(f"{price:.2f}"))
    seq = [100]
    client._signed_request = Mock(side_effect=lambda *_a, **_k: {"orderId": seq.__setitem__(0, seq[0] + 1) or seq[0], "clientOrderId": f"cid-{seq[0]}"})
    client.cancel_order = Mock(return_value={"status": "CANCELED"})

    entry_id = rig.order(1.0, distance=10.0)
    rig.fill(entry_id, 1.0)
    payload = {"protection": {"stop_loss_price": 90.0}}
    res = sync_native_stop_after_live_fill(
        strategy_id=rig.SID, client=client, payload=payload, symbol="BTC/USDT",
        signal_type="open_long", exchange_config={"exchange_id": "binance", "credential_id": 1},
        market_type="spot", order_id=entry_id, run_id=rig.run_id,
    )
    assert len(res["placed"]) == 1
    assert load_native_stop_state(rig.SID)["legs"]["BTC/USDT|spot|long"]["order_id"] == "101"

    # Before a spot sell, Binance Spot's locking STOP_LOSS_LIMIT is cancelled to unlock base balance.
    assert release_locking_spot_native_stop(strategy_id=rig.SID, client=client, symbol="BTC/USDT", pos_side="long") is True
    client.cancel_order.assert_called_once_with(symbol="BTC/USDT", order_id="101", client_order_id="cid-101")
    assert load_native_stop_state(rig.SID)["legs"] == {}

    # Partial sell leaves 0.6 BTC -> re-arms STOP_LOSS_LIMIT for exact 0.6 remainder.
    assert rig.run([100.0]) == []
    rig.fill(rig.order(0.4, action="reduce", distance=None), 0.4, action="reduce")
    res2 = sync_native_stop_after_live_fill(
        strategy_id=rig.SID, client=client, payload={}, symbol="BTC/USDT",
        signal_type="reduce_long", exchange_config={"exchange_id": "binance", "credential_id": 1},
        market_type="spot", order_id=0, run_id=rig.run_id,
    )
    assert len(res2["placed"]) == 1
    tracked = load_native_stop_state(rig.SID)["legs"]["BTC/USDT|spot|long"]
    assert tracked["quantity"] == pytest.approx(0.6) and tracked["stop_price"] == pytest.approx(90.0)


def test_unknown_protection_pause_only_persists_across_restarts(live_gateway_rig):
    rig = live_gateway_rig
    rig.trading_config_extra = {"unknown_protection_mode": "pause_only"}
    order_id = rig.order(1.0, distance=10.0)
    rig.restart()
    rig.fill(order_id, 1.0)
    rig.query("DELETE FROM pending_orders")

    assert rig.run([100.0, 100.0, rig.stop_price(15.0)]) == []
    assert rig.blocked and rig.position
    assert len(rig.notices) == 1
    assert any(level == "error" and "mode=pause_only" in text for level, text in rig.logs)

    # Process restart and new run keep pause_only consistently without closing or duplicating alarms.
    assert rig.run([100.0, 100.0]) == [] and rig.blocked
    rig.restart()
    assert rig.run([100.0, 100.0]) == [] and rig.blocked
    assert len(rig.notices) == 1

    rig.query("DELETE FROM qd_strategy_positions")
    assert rig.run([100.0, 100.0]) == [] and not rig.blocked


def test_unknown_protection_emergency_stop_loss_protects_syncs_native_stop_and_survives_restart(
    live_gateway_rig, monkeypatch,
):
    import json

    from app.services.live_trading.native_stop_sync import sync_running_strategies_native_stops

    rig = live_gateway_rig
    rig.trading_config_extra = {
        "unknown_protection_mode": "emergency_stop_loss",
        "unknown_protection_stop_loss_pct": 0.05,
    }
    rig.query(
        """UPDATE qd_strategies_trading
           SET status = 'running', exchange_config = %s, trading_config = %s
           WHERE id = %s""",
        (json.dumps({"exchange_id": "binance", "credential_id": 1}),
         json.dumps({"exchange_id": "binance", "credential_id": 1, **rig.trading_config_extra}), rig.SID),
    )
    venue = _fake_native_stop_venue(monkeypatch)

    order_id = rig.order(2.0, distance=10.0)
    rig.restart()
    rig.fill(order_id, 2.0)
    rig.query("DELETE FROM pending_orders")

    # Confirmed unknown leg attaches 5% emergency stop (95 long / 105 short) while keeping entries paused.
    assert rig.run([100.0, 100.0]) == []
    assert rig.blocked and rig.position
    assert len(rig.notices) == 1
    assert any(level == "error" and "mode=emergency_stop_loss" in text for level, text in rig.logs)

    # Live native stop sync picks up the emergency stop immediately!
    assert sync_running_strategies_native_stops() == 1
    assert len(venue["open_orders"]) == 1
    assert venue["placed"][-1]["quantity"] == pytest.approx(2.0)
    assert venue["placed"][-1]["stop_price"] == pytest.approx(rig.stop_price(5.0))

    # Process restart and new run preserve the exact emergency stop and paused entries without re-alerting.
    assert rig.run([rig.stop_price(4.0)]) == [] and rig.blocked
    rig.restart()
    assert rig.run([rig.stop_price(4.0)]) == [] and rig.blocked
    assert len(rig.notices) == 1

    # Crossing the 5% emergency stop fires a stop_loss close!
    exits = rig.run([rig.stop_price(5.2)])
    assert len(exits) == 1 and exits[0]["signal_type"] == f"close_{rig.side}"
    assert float(exits[0]["amount"]) == pytest.approx(2.0)
    rig.settle_exit(exits[0]["id"])
    assert len(rig.run([rig.stop_price(5.2)])) == len(exits) and rig.position == {} and not rig.blocked


def test_unknown_protection_auto_close_queues_once_survives_restart_and_resumes_when_flat(live_gateway_rig):
    rig = live_gateway_rig
    rig.trading_config_extra = {"unknown_protection_mode": "auto_close"}
    order_id = rig.order(1.5, distance=10.0)
    rig.restart()
    rig.fill(order_id, 1.5)
    rig.query("DELETE FROM pending_orders")

    # Confirmed unknown leg queues ONE automatic market close while keeping entries paused (no duplicates!).
    exits = rig.run([100.0, 100.0, 100.0, 100.0])
    assert len(exits) == 1
    assert exits[0]["signal_type"] == f"close_{rig.side}"
    assert float(exits[0]["amount"]) == pytest.approx(1.5)
    assert rig.blocked and len(rig.notices) == 1
    assert any(level == "error" and "mode=auto_close" in text for level, text in rig.logs)

    # Process restart while close is still open: stays paused and does NOT submit a duplicate close.
    exits_restart = rig.run([100.0, 100.0])
    assert len(exits_restart) == 1 and rig.blocked

    # If the first close only partially closed (0.5 filled, 1.0 remaining) and terminated before restart,
    # the next run retries auto_close for the remaining 1.0!
    rig.query("UPDATE pending_orders SET status = 'cancelled' WHERE id = %s", (exits[0]["id"],))
    rig.restart()
    exits_retry = rig.run([100.0, 100.0])
    assert len(exits_retry) == 2 and float(exits_retry[1]["amount"]) == pytest.approx(1.5)

    # Once the close fills flat, unresolved clears and entries resume!
    rig.settle_exit(exits_retry[1]["id"])
    rig.run([100.0, 100.0])
    assert rig.position == {} and not rig.blocked


def test_unknown_protection_mode_upgrade_across_restart(monkeypatch, runtime_db):
    rig = GatewayLedgerRig(monkeypatch, runtime_db[0], "live", "swap", "long")
    assert rig.run([100.0]) == [] and _clean(rig)
    order_id = rig.order(1.0, distance=10.0)
    rig.restart()
    rig.fill(order_id, 1.0)
    rig.query("DELETE FROM pending_orders")

    # Start in pause_only -> unresolved, no close.
    rig.trading_config_extra = {"unknown_protection_mode": "pause_only"}
    assert rig.run([100.0, 100.0]) == [] and rig.blocked

    # Operator switches config to auto_close and restarts -> upgrades cleanly and closes the leg!
    rig.trading_config_extra = {"unknown_protection_mode": "auto_close"}
    rig.restart()
    exits = rig.run([100.0, 100.0])
    assert len(exits) == 1 and exits[0]["signal_type"] == "close_long"
    assert float(exits[0]["amount"]) == pytest.approx(1.0)
