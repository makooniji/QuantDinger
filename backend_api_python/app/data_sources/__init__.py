"""Market data adapters with caching, rate limiting and circuit breakers.

The provider protection design draws on daily_stock_analysis.
"""
from app.data_sources.factory import DataSourceFactory
from app.data_sources.errors import DataSourceError, UnsupportedMarketError

__all__ = [
    "DataSourceFactory",
    "DataSourceError",
    "UnsupportedMarketError",
]
from app.data_sources.circuit_breaker import (
    CircuitBreaker,
    get_realtime_circuit_breaker
)
from app.data_sources.cache_manager import (
    DataCache,
    get_realtime_cache,
    get_kline_cache,
    get_stock_info_cache
)
from app.data_sources.binance_futures_positioning import (
    BinanceFuturesPositioningClient,
    get_binance_futures_positioning_client,
)
from app.data_sources.rate_limiter import (
    RateLimiter,
    get_random_user_agent,
    random_sleep,
    retry_with_backoff
)

__all__ = [
    'DataSourceFactory',
    'BinanceFuturesPositioningClient',
    'get_binance_futures_positioning_client',
    'CircuitBreaker',
    'get_realtime_circuit_breaker',
    'DataCache',
    'get_realtime_cache',
    'get_kline_cache',
    'get_stock_info_cache',
    'RateLimiter',
    'get_random_user_agent',
    'random_sleep',
    'retry_with_backoff',
]
