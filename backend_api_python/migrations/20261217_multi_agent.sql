-- Paper-only multi-agent BTC desk and strategy lab. Times are epoch seconds.
CREATE TABLE IF NOT EXISTS qd_agent_desk_accounts (
    user_id INTEGER PRIMARY KEY REFERENCES qd_users(id) ON DELETE CASCADE,
    cash DOUBLE PRECISION NOT NULL,
    btc DOUBLE PRECISION NOT NULL DEFAULT 0,
    entry DOUBLE PRECISION NOT NULL DEFAULT 0,
    peak DOUBLE PRECISION NOT NULL,
    first_price DOUBLE PRECISION,
    halted BOOLEAN NOT NULL DEFAULT FALSE,
    worker_seen_at BIGINT NOT NULL DEFAULT 0,
    claude_ready BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS qd_agent_desk_marks (
    id BIGSERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES qd_users(id) ON DELETE CASCADE,
    ts BIGINT NOT NULL,
    price DOUBLE PRECISION NOT NULL,
    equity DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_agent_desk_marks ON qd_agent_desk_marks (user_id, ts);

CREATE TABLE IF NOT EXISTS qd_agent_desk_trades (
    id BIGSERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES qd_users(id) ON DELETE CASCADE,
    ts BIGINT NOT NULL,
    side TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    price DOUBLE PRECISION NOT NULL,
    btc DOUBLE PRECISION NOT NULL,
    fee DOUBLE PRECISION NOT NULL,
    reason TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_agent_desk_trades ON qd_agent_desk_trades (user_id, id DESC);

CREATE TABLE IF NOT EXISTS qd_agent_desk_rounds (
    id BIGSERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES qd_users(id) ON DELETE CASCADE,
    bar BIGINT NOT NULL,
    started_at BIGINT NOT NULL,
    finished_at BIGINT,
    status TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'done', 'error')),
    active JSONB NOT NULL DEFAULT '[]'::jsonb,
    said JSONB NOT NULL DEFAULT '{}'::jsonb,
    price DOUBLE PRECISION,
    rating TEXT,
    risk_cap DOUBLE PRECISION,
    weight DOUBLE PRECISION,
    side TEXT,
    cost DOUBLE PRECISION,
    error TEXT
);
CREATE INDEX IF NOT EXISTS idx_agent_desk_rounds ON qd_agent_desk_rounds (user_id, id DESC);

CREATE TABLE IF NOT EXISTS qd_strategy_lab_batches (
    id BIGSERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES qd_users(id) ON DELETE CASCADE,
    night DATE,
    started_at BIGINT NOT NULL,
    finished_at BIGINT,
    status TEXT NOT NULL DEFAULT 'proposing' CHECK (status IN ('proposing', 'testing', 'done', 'error')),
    cost DOUBLE PRECISION,
    error TEXT,
    UNIQUE (user_id, night)
);

CREATE TABLE IF NOT EXISTS qd_strategy_lab_ideas (
    id BIGSERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES qd_users(id) ON DELETE CASCADE,
    batch_id BIGINT NOT NULL REFERENCES qd_strategy_lab_batches(id) ON DELETE CASCADE,
    idea JSONB NOT NULL,
    stage TEXT NOT NULL DEFAULT 'new' CHECK (stage IN (
        'new', 'screened', 'broken', 'tested', 'final_failed', 'waiting', 'paper', 'rejected', 'launch_failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    reason TEXT,
    eras JSONB,
    final JSONB,
    bar DOUBLE PRECISION,
    strategy_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_strategy_lab_ideas ON qd_strategy_lab_ideas (user_id, id DESC);

-- Entry signals of running simulated strategies, held for a person's decision. An approval opens a position in this
-- paper book only; trade_id is the strategy's own simulated opening fill.
CREATE TABLE IF NOT EXISTS qd_agent_signals (
    id BIGSERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES qd_users(id) ON DELETE CASCADE,
    strategy_id INTEGER NOT NULL,
    strategy_name TEXT NOT NULL,
    trade_id INTEGER NOT NULL UNIQUE,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL CHECK (side IN ('long', 'short')),
    price DOUBLE PRECISION NOT NULL,
    amount DOUBLE PRECISION NOT NULL,
    created_at BIGINT NOT NULL,
    expires_at BIGINT NOT NULL,
    status TEXT NOT NULL DEFAULT 'new' CHECK (status IN (
        'new', 'pending', 'approved', 'rejected', 'expired', 'missed', 'closed')),
    analysis JSONB,
    decided_at BIGINT,
    fill_price DOUBLE PRECISION,
    exit_price DOUBLE PRECISION,
    exit_at BIGINT,
    pnl DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS idx_agent_signals ON qd_agent_signals (user_id, id DESC);
