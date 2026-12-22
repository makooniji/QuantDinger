-- Lab retries after a usage limit, and one row per notice so that no event is told twice. Times are epoch seconds.
ALTER TABLE qd_strategy_lab_batches ADD COLUMN IF NOT EXISTS tries INTEGER NOT NULL DEFAULT 1;
ALTER TABLE qd_strategy_lab_batches ADD COLUMN IF NOT EXISTS retry_at BIGINT;

CREATE TABLE IF NOT EXISTS qd_agent_notices (
    id BIGSERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES qd_users(id) ON DELETE CASCADE,
    key TEXT NOT NULL,          -- names the event, e.g. close:41
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    speech TEXT,                -- what the Jarvis HUD says; NULL stays silent
    created_at BIGINT NOT NULL,
    results JSONB,              -- per channel; NULL means the worker stopped before it was sent
    UNIQUE (user_id, key)
);
CREATE INDEX IF NOT EXISTS idx_agent_notices ON qd_agent_notices (user_id, id DESC);

-- The latest entry watch of each running simulated strategy.
CREATE TABLE IF NOT EXISTS qd_agent_watch (
    strategy_id INTEGER PRIMARY KEY REFERENCES qd_strategies_trading(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES qd_users(id) ON DELETE CASCADE,
    key TEXT NOT NULL,          -- candle, code version, position side and parameters it was worked out for
    data JSONB NOT NULL,
    updated_at BIGINT NOT NULL,
    seen_at BIGINT NOT NULL DEFAULT 0,  -- the last check for outages
    told_direction TEXT,        -- the trend direction the person knows
    told_at BIGINT NOT NULL DEFAULT 0
);
