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
    )
    with admin.cursor() as cur:
        cur.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        for table in tables:
            cur.execute(sql.SQL("CREATE TABLE {}.{} (LIKE public.{} INCLUDING DEFAULTS INCLUDING INDEXES)").format(
                sql.Identifier(schema), sql.Identifier(table), sql.Identifier(table),
            ))
            if table not in {"qd_strategy_runtime_leases", "qd_strategy_event_subscriptions"}:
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
        self.position, self.logs, self.stopped = None, [], []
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
        return rt.TradingExecutor(external_bar_triggers=False)

    def run(self, prices, *, enter=False, handoff=True):
        """One runtime lifetime; a handoff leaves the run open, as a process restart does."""
        from unittest.mock import Mock

        import pandas as pd

        from app.services import trading_executor as rt, virtual_trading

        executor, orders, ticks, price = self.executor(), [], iter(prices), [45000.0]
        end = pd.Timestamp.now(tz="UTC").tz_localize(None).floor("15min") - pd.Timedelta("15min")
        frame = pd.DataFrame({"open": 45000.0, "high": 45010.0, "low": 44990.0, "close": 45000.0, "volume": 1.0},
                             index=pd.date_range(end=end, periods=50, freq="15min"))
        member = {"key": self.KEY, "market": "Crypto", "symbol": "BTC/USDT", "market_type": "swap", "exchange_id": "binance"}
        strategy = {"id": self.SID, "user_id": 1, "execution_mode": self.mode, "initial_capital": 1000,
                    "desired_runtime_epoch": self.epoch, "trading_config": {"params": {"enter": enter}}}

        def running(*_args):
            price[0] = next(ticks, None)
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

    def warnings(self):
        return [text for level, text in self.logs if level == "warning"]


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
def test_new_run_warns_instead_of_applying_an_old_stop_to_another_position(protected, change):
    protected.stop()
    protected.epoch += 1
    protected.hold(**change)
    assert protected.run(PROTECTION_TICKS) == []
    assert len(protected.warnings()) == 1 and "position changed" in protected.warnings()[0]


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
