"""Public Binance USDS-M Futures positioning data (Open Interest & Retail L/S Ratio).

Fetches unauthenticated Binance Futures public statistics:
- GET /futures/data/openInterestHist
- GET /futures/data/globalLongShortAccountRatio

Provides timeout/retry handling, bounded monotonic TTL caching, dirty-point
filtering (OI <= 0, ratio <= 0, null/non-finite), strict anti-lookahead
truncation (timestamp <= closed bar close time), and causal bar alignment.
"""

from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Mapping, Optional

import numpy as np
import pandas as pd
import requests

from app.config import CryptoPublicConfig
from app.utils.binance_request_guard import binance_request_guard, traced_binance_request
from app.utils.exchange_request_budget import ExchangeRateLimitError
from app.utils.logger import get_logger
from app.utils.market_http import public_session

logger = get_logger(__name__)

BINANCE_FAPI_BASE_URL = "https://fapi.binance.com"
OPEN_INTEREST_HIST_PATH = "/futures/data/openInterestHist"
GLOBAL_LONG_SHORT_ACCOUNT_RATIO_PATH = "/futures/data/globalLongShortAccountRatio"

POSITIONING_FIELDS = frozenset({"open_interest", "long_short_ratio"})

SUPPORTED_PERIOD_SECONDS: dict[str, int] = {
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "2h": 7200,
    "4h": 14400,
    "6h": 21600,
    "12h": 43200,
    "1d": 86400,
}

_MAX_PAGE_LIMIT = 500
_MAX_PAGES_PER_FETCH = 4
_DEFAULT_CACHE_TTL_SECONDS = 300.0
_DEFAULT_MAX_CACHED_POINTS = 2048
_DEFAULT_MAX_RETRIES = 2
_DEFAULT_RETRY_BACKOFF_SECONDS = 0.4


class BinanceFuturesPositioningError(RuntimeError):
    """Raised when a Binance public futures positioning response is invalid."""


def normalize_binance_futures_symbol(symbol: object) -> str:
    """Normalize canonical or exchange symbols (e.g. Crypto:BTC/USDT@swap) to BTCUSDT."""
    raw = str(symbol or "").strip().upper()
    if not raw:
        raise ValueError("symbol is required")
    if "@" in raw:
        raw = raw.split("@", 1)[0]
    if ":" in raw:
        prefix, rest = raw.split(":", 1)
        if prefix in {"CRYPTO", "CRYPTOCURRENCY"}:
            raw = rest
        else:
            raw = prefix
    if ":" in raw:
        raw = raw.split(":", 1)[0]
    if "/" in raw:
        base, quote = raw.split("/", 1)
        return f"{base.strip()}{quote.strip()}"
    return raw


def normalize_period(period: object) -> str:
    value = str(period or "").strip().lower()
    if value not in SUPPORTED_PERIOD_SECONDS:
        raise ValueError(f"Unsupported Binance futures positioning period: {period!r}")
    return value


def _to_utc_ms(value: Any) -> int:
    if isinstance(value, (int, np.integer)):
        num = int(value)
        return num if abs(num) >= 10_000_000_000 else num * 1000
    if isinstance(value, (float, np.floating)):
        if not math.isfinite(float(value)):
            raise ValueError(f"Non-finite timestamp: {value!r}")
        num = int(value)
        return num if abs(num) >= 10_000_000_000 else num * 1000
    if isinstance(value, datetime):
        dt = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
        return int(dt.astimezone(timezone.utc).timestamp() * 1000)
    ts = pd.Timestamp(value)
    if pd.isna(ts):
        raise ValueError(f"Invalid timestamp: {value!r}")
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    else:
        ts = ts.tz_convert("UTC")
    return int(ts.timestamp() * 1000)


def _positive_finite_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str) and not value.strip():
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed) or parsed <= 0.0:
        return None
    return parsed


def _parse_metric_rows(
    payload: Any,
    *,
    value_field: str,
    cutoff_close_ms: Optional[int] = None,
) -> tuple[list[tuple[int, float]], int, int]:
    """Parse Binance positioning rows, filtering dirty points and future timestamps.

    Returns ``(sorted_valid_points, dirty_rows_dropped, future_rows_truncated)``.
    """
    if not isinstance(payload, list):
        raise BinanceFuturesPositioningError(
            f"Expected list payload for {value_field}, got {type(payload).__name__}"
        )
    deduped: dict[int, float] = {}
    dirty_dropped = 0
    future_truncated = 0

    for row in payload:
        if not isinstance(row, Mapping):
            dirty_dropped += 1
            continue
        raw_ts = row.get("timestamp")
        try:
            ts_ms = int(float(raw_ts))
        except (TypeError, ValueError):
            dirty_dropped += 1
            continue
        if ts_ms <= 0:
            dirty_dropped += 1
            continue
        if cutoff_close_ms is not None and ts_ms > cutoff_close_ms:
            future_truncated += 1
            continue
        val = _positive_finite_float(row.get(value_field))
        if val is None:
            dirty_dropped += 1
            continue
        deduped[ts_ms] = val

    points = sorted(deduped.items(), key=lambda item: item[0])
    return points, dirty_dropped, future_truncated


def parse_open_interest_rows(
    payload: Any,
    *,
    cutoff_close_ms: Optional[int] = None,
) -> tuple[list[tuple[int, float]], int, int]:
    return _parse_metric_rows(
        payload,
        value_field="sumOpenInterest",
        cutoff_close_ms=cutoff_close_ms,
    )


def parse_long_short_ratio_rows(
    payload: Any,
    *,
    cutoff_close_ms: Optional[int] = None,
) -> tuple[list[tuple[int, float]], int, int]:
    return _parse_metric_rows(
        payload,
        value_field="longShortRatio",
        cutoff_close_ms=cutoff_close_ms,
    )


def align_positioning_to_bars(
    frame: pd.DataFrame,
    *,
    open_interest_points: Iterable[tuple[int, float]] | None = None,
    long_short_ratio_points: Iterable[tuple[int, float]] | None = None,
    timeframe: str = "4h",
    cutoff_close: Any = None,
) -> pd.DataFrame:
    """Causally align positioning observations onto bar-open-indexed OHLCV frames.

    Each bar indexed at ``t_open`` closes at ``t_close = t_open + bar_delta``.
    Only observations with ``t_open < ts <= min(t_close, cutoff_close)`` are
    mapped to that bar (taking the latest valid observation in that interval).
    Missing or filtered dirty points remain ``NaN`` and are never forward-filled
    across bars.
    """
    if frame is None or frame.empty:
        return frame.copy() if isinstance(frame, pd.DataFrame) else pd.DataFrame()
    period = normalize_period(timeframe)
    bar_delta_ms = SUPPORTED_PERIOD_SECONDS[period] * 1000
    enriched = frame.copy()

    idx = pd.DatetimeIndex(pd.to_datetime(enriched.index, errors="coerce"))
    if idx.tz is not None:
        idx = idx.tz_convert("UTC").tz_localize(None)
    bar_open_ms = idx.as_unit("ms").asi8.astype(np.int64)
    bar_close_ms = bar_open_ms + bar_delta_ms
    max_bar_close_ms = int(bar_close_ms.max())
    effective_cutoff_ms = (
        min(_to_utc_ms(cutoff_close), max_bar_close_ms)
        if cutoff_close is not None
        else max_bar_close_ms
    )

    def _align_series(points: Iterable[tuple[int, float]]) -> np.ndarray:
        out = np.full(len(enriched), np.nan, dtype=np.float64)
        valid: dict[int, float] = {}
        for raw_ts, raw_val in points:
            ts_ms = int(raw_ts)
            val = _positive_finite_float(raw_val)
            if val is None or ts_ms <= 0 or ts_ms > effective_cutoff_ms:
                continue
            valid[ts_ms] = val
        if not valid:
            return out
        ordered = sorted(valid.items(), key=lambda item: item[0])
        ts_arr = np.fromiter((item[0] for item in ordered), dtype=np.int64, count=len(ordered))
        val_arr = np.fromiter((item[1] for item in ordered), dtype=np.float64, count=len(ordered))

        capped_close = np.minimum(bar_close_ms, effective_cutoff_ms)
        pos = np.searchsorted(ts_arr, capped_close, side="right") - 1
        in_bounds = pos >= 0
        matched_ts = np.where(in_bounds, ts_arr[np.maximum(pos, 0)], -1)
        valid_match = in_bounds & (matched_ts > bar_open_ms) & (matched_ts <= effective_cutoff_ms)
        out[valid_match] = val_arr[pos[valid_match]]
        return out

    if open_interest_points is not None:
        enriched["open_interest"] = _align_series(open_interest_points)
    if long_short_ratio_points is not None:
        enriched["long_short_ratio"] = _align_series(long_short_ratio_points)
    return enriched


@dataclass
class _SeriesCacheEntry:
    points: dict[int, float] = field(default_factory=dict)
    fetched_at: float = 0.0
    last_cutoff_ms: int = 0


class BinanceFuturesPositioningClient:
    """Minimal, observable public client for Binance Futures OI and L/S history."""

    def __init__(
        self,
        *,
        base_url: str = BINANCE_FAPI_BASE_URL,
        timeout_ms: Optional[int] = None,
        proxy: Optional[str] = None,
        cache_ttl_sec: float = _DEFAULT_CACHE_TTL_SECONDS,
        max_cached_points: int = _DEFAULT_MAX_CACHED_POINTS,
        max_retries: int = _DEFAULT_MAX_RETRIES,
        retry_backoff_sec: float = _DEFAULT_RETRY_BACKOFF_SECONDS,
        http_get: Optional[Callable[..., requests.Response]] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        monotonic_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self.base_url = str(base_url or BINANCE_FAPI_BASE_URL).rstrip("/")
        raw_timeout_ms = CryptoPublicConfig.TIMEOUT if timeout_ms is None else timeout_ms
        self.timeout = max(float(raw_timeout_ms or 10000) / 1000.0, 1.0)
        resolved_proxy = CryptoPublicConfig.PROXY if proxy is None else proxy
        self._proxies = {"http": resolved_proxy, "https": resolved_proxy} if resolved_proxy else None
        self.cache_ttl_sec = max(0.0, float(cache_ttl_sec))
        self.max_cached_points = max(64, int(max_cached_points))
        self.max_retries = max(0, int(max_retries))
        self.retry_backoff_sec = max(0.0, float(retry_backoff_sec))
        self._http_get = http_get
        self._sleep = sleep_fn
        self._monotonic = monotonic_fn

        self._lock = threading.RLock()
        self._cache: dict[tuple[str, str, str], _SeriesCacheEntry] = {}
        self._stats: dict[str, Any] = {
            "requests": 0,
            "cache_hits": 0,
            "cache_misses": 0,
            "retries": 0,
            "dirty_rows_dropped": 0,
            "future_rows_truncated": 0,
            "api_errors": 0,
            "degraded_reads": 0,
            "last_error": "",
            "last_fetch_at": 0.0,
        }

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._stats)

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()

    def fetch_open_interest_history(
        self,
        symbol: str,
        period: str = "4h",
        *,
        cutoff_close: Any,
        start_time: Any = None,
        limit: int = _MAX_PAGE_LIMIT,
    ) -> list[tuple[int, float]]:
        return self._fetch_series(
            metric_kind="open_interest",
            path=OPEN_INTEREST_HIST_PATH,
            parser=parse_open_interest_rows,
            symbol=symbol,
            period=period,
            cutoff_close=cutoff_close,
            start_time=start_time,
            limit=limit,
        )

    def fetch_long_short_account_ratio(
        self,
        symbol: str,
        period: str = "4h",
        *,
        cutoff_close: Any,
        start_time: Any = None,
        limit: int = _MAX_PAGE_LIMIT,
    ) -> list[tuple[int, float]]:
        return self._fetch_series(
            metric_kind="long_short_ratio",
            path=GLOBAL_LONG_SHORT_ACCOUNT_RATIO_PATH,
            parser=parse_long_short_ratio_rows,
            symbol=symbol,
            period=period,
            cutoff_close=cutoff_close,
            start_time=start_time,
            limit=limit,
        )

    def enrich_ohlcv_frame(
        self,
        frame: pd.DataFrame,
        *,
        symbol: str,
        period: str = "4h",
        fields: Iterable[str] = ("open_interest", "long_short_ratio"),
        cutoff_close: Any = None,
    ) -> pd.DataFrame:
        """Fetch and causally attach requested positioning columns onto an OHLCV frame."""
        if frame is None or frame.empty:
            return frame.copy() if isinstance(frame, pd.DataFrame) else pd.DataFrame()
        normalized_period = normalize_period(period)
        requested = {str(item).strip().lower() for item in fields} & POSITIONING_FIELDS
        if not requested:
            return frame.copy()

        idx = pd.DatetimeIndex(pd.to_datetime(frame.index, errors="coerce"))
        if idx.tz is not None:
            idx = idx.tz_convert("UTC").tz_localize(None)
        bar_delta = pd.Timedelta(seconds=SUPPORTED_PERIOD_SECONDS[normalized_period])
        max_bar_close = idx.max() + bar_delta
        effective_cutoff = (
            min(pd.Timestamp(_to_utc_ms(cutoff_close), unit="ms"), max_bar_close)
            if cutoff_close is not None
            else max_bar_close
        )
        start_bound = idx.min()

        oi_points = (
            self.fetch_open_interest_history(
                symbol,
                normalized_period,
                cutoff_close=effective_cutoff,
                start_time=start_bound,
            )
            if "open_interest" in requested
            else None
        )
        ls_points = (
            self.fetch_long_short_account_ratio(
                symbol,
                normalized_period,
                cutoff_close=effective_cutoff,
                start_time=start_bound,
            )
            if "long_short_ratio" in requested
            else None
        )
        return align_positioning_to_bars(
            frame,
            open_interest_points=oi_points,
            long_short_ratio_points=ls_points,
            timeframe=normalized_period,
            cutoff_close=effective_cutoff,
        )

    def _fetch_series(
        self,
        *,
        metric_kind: str,
        path: str,
        parser: Callable[..., tuple[list[tuple[int, float]], int, int]],
        symbol: str,
        period: str,
        cutoff_close: Any,
        start_time: Any = None,
        limit: int = _MAX_PAGE_LIMIT,
    ) -> list[tuple[int, float]]:
        native_symbol = normalize_binance_futures_symbol(symbol)
        normalized_period = normalize_period(period)
        cutoff_ms = _to_utc_ms(cutoff_close)
        start_ms = _to_utc_ms(start_time) if start_time is not None else None
        page_limit = max(1, min(int(limit or _MAX_PAGE_LIMIT), _MAX_PAGE_LIMIT))
        cache_key = (metric_kind, native_symbol, normalized_period)

        now_mono = self._monotonic()
        with self._lock:
            entry = self._cache.get(cache_key)
            if (
                entry is not None
                and entry.points
                and (now_mono - entry.fetched_at) < self.cache_ttl_sec
                and cutoff_ms <= entry.last_cutoff_ms
            ):
                self._stats["cache_hits"] += 1
                return self._slice_points(entry.points, cutoff_ms=cutoff_ms, start_ms=start_ms)
            self._stats["cache_misses"] += 1

        try:
            fetched_points, dirty_dropped, future_truncated = self._request_paginated(
                path=path,
                parser=parser,
                native_symbol=native_symbol,
                period=normalized_period,
                cutoff_ms=cutoff_ms,
                start_ms=start_ms,
                page_limit=page_limit,
            )
        except Exception as exc:
            with self._lock:
                self._stats["api_errors"] += 1
                self._stats["last_error"] = str(exc)[:240]
                cached_entry = self._cache.get(cache_key)
                degraded = (
                    self._slice_points(cached_entry.points, cutoff_ms=cutoff_ms, start_ms=start_ms)
                    if cached_entry is not None and cached_entry.points
                    else []
                )
                self._stats["degraded_reads"] += 1
            logger.warning(
                "Binance futures %s fetch failed for %s %s (cutoff_ms=%s); "
                "degrading to %s cached point(s): %s",
                metric_kind,
                native_symbol,
                normalized_period,
                cutoff_ms,
                len(degraded),
                exc,
            )
            return degraded

        with self._lock:
            entry = self._cache.get(cache_key)
            if entry is None:
                entry = _SeriesCacheEntry()
                self._cache[cache_key] = entry
            for ts_ms, value in fetched_points:
                entry.points[ts_ms] = value
            if len(entry.points) > self.max_cached_points:
                keep_keys = sorted(entry.points)[-self.max_cached_points :]
                entry.points = {key: entry.points[key] for key in keep_keys}
            entry.fetched_at = self._monotonic()
            entry.last_cutoff_ms = max(entry.last_cutoff_ms, cutoff_ms)
            self._stats["dirty_rows_dropped"] += dirty_dropped
            self._stats["future_rows_truncated"] += future_truncated
            self._stats["last_fetch_at"] = time.time()
            sliced = self._slice_points(entry.points, cutoff_ms=cutoff_ms, start_ms=start_ms)

        if dirty_dropped or future_truncated:
            logger.info(
                "Binance futures %s %s %s: kept=%s dirty_dropped=%s future_truncated=%s",
                metric_kind,
                native_symbol,
                normalized_period,
                len(sliced),
                dirty_dropped,
                future_truncated,
            )
        return sliced

    @staticmethod
    def _slice_points(
        points: Mapping[int, float],
        *,
        cutoff_ms: int,
        start_ms: Optional[int],
    ) -> list[tuple[int, float]]:
        return sorted(
            (ts_ms, value)
            for ts_ms, value in points.items()
            if ts_ms <= cutoff_ms and (start_ms is None or ts_ms >= start_ms)
        )

    def _request_paginated(
        self,
        *,
        path: str,
        parser: Callable[..., tuple[list[tuple[int, float]], int, int]],
        native_symbol: str,
        period: str,
        cutoff_ms: int,
        start_ms: Optional[int],
        page_limit: int,
    ) -> tuple[list[tuple[int, float]], int, int]:
        """Fetch one or more backward pages ending at ``cutoff_ms``.

        Binance /futures/data/* retains only the latest ~30 days and rejects
        ``startTime`` values older than its retention window, so pagination
        walks backwards with ``endTime`` and stops when covered or exhausted.
        """
        collected: dict[int, float] = {}
        dirty_total = 0
        future_total = 0
        cursor_end_ms = cutoff_ms

        for _ in range(_MAX_PAGES_PER_FETCH):
            params: dict[str, Any] = {
                "symbol": native_symbol,
                "period": period,
                "limit": page_limit,
                "endTime": cursor_end_ms,
            }
            payload = self._get_json(self.base_url + path, params)
            points, dirty, future = parser(payload, cutoff_close_ms=cutoff_ms)
            dirty_total += dirty
            future_total += future
            if not points:
                break
            earliest_ms = points[0][0]
            for ts_ms, value in points:
                collected[ts_ms] = value
            if start_ms is None or earliest_ms <= start_ms or len(payload) < page_limit:
                break
            next_end_ms = earliest_ms - 1
            if next_end_ms >= cursor_end_ms:
                break
            cursor_end_ms = next_end_ms

        return sorted(collected.items(), key=lambda item: item[0]), dirty_total, future_total

    def _get_json(self, url: str, params: dict[str, Any]) -> Any:
        last_exc: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            with self._lock:
                self._stats["requests"] += 1
            try:
                binance_request_guard.before_request(url, public=True, params=params)
                getter = self._http_get or public_session().get
                response = traced_binance_request(
                    lambda: getter(
                        url,
                        params=params,
                        timeout=self.timeout,
                        proxies=self._proxies,
                        headers={"User-Agent": "QuantDinger/5 public-market"},
                    ),
                    url,
                )
                try:
                    binance_request_guard.observe(
                        url,
                        response.status_code,
                        getattr(response, "headers", {}),
                        getattr(response, "text", ""),
                    )
                except Exception:
                    response.close()
                    raise

                status = int(getattr(response, "status_code", 0) or 0)
                if status >= 500:
                    detail = str(getattr(response, "text", "") or "").strip()[:300]
                    response.close()
                    raise BinanceFuturesPositioningError(
                        f"Binance positioning HTTP {status}: {detail or 'server error'}"
                    )
                if status >= 400:
                    detail = str(getattr(response, "text", "") or "").strip()[:300]
                    response.close()
                    raise _NonRetryablePositioningError(
                        f"Binance positioning HTTP {status}: {detail or 'client error'}"
                    )
                payload = response.json()
                if isinstance(payload, dict) and payload.get("code") not in (None, 0, "0", 200, "200"):
                    raise _NonRetryablePositioningError(
                        f"Binance positioning API error {payload.get('code')}: "
                        f"{payload.get('msg') or payload}"
                    )
                return payload
            except (ExchangeRateLimitError, _NonRetryablePositioningError):
                raise
            except (requests.RequestException, BinanceFuturesPositioningError, ValueError) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    with self._lock:
                        self._stats["retries"] += 1
                    delay = self.retry_backoff_sec * (2**attempt)
                    if delay > 0:
                        self._sleep(delay)
                    continue
                raise BinanceFuturesPositioningError(str(exc)) from exc
        raise BinanceFuturesPositioningError(str(last_exc or "Binance positioning request failed"))


class _NonRetryablePositioningError(BinanceFuturesPositioningError):
    """HTTP 4xx or explicit API rejection that should not be retried."""


_default_client_lock = threading.Lock()
_default_client: Optional[BinanceFuturesPositioningClient] = None


def get_binance_futures_positioning_client() -> BinanceFuturesPositioningClient:
    global _default_client
    if _default_client is None:
        with _default_client_lock:
            if _default_client is None:
                _default_client = BinanceFuturesPositioningClient()
    return _default_client


def subscription_positioning_fields(manifest: Any) -> dict[str, set[str]]:
    """Return ``{frequency: requested_positioning_fields}`` declared by a manifest."""
    requested: dict[str, set[str]] = {}
    for sub in getattr(manifest, "subscriptions", ()) or ():
        freq = str(getattr(sub, "frequency", "") or "").strip().lower()
        fields = {
            str(item).strip().lower()
            for item in (getattr(sub, "fields", ()) or ())
        } & POSITIONING_FIELDS
        if freq and fields:
            requested.setdefault(freq, set()).update(fields)
    return requested


def _is_crypto_swap_member(member: Mapping[str, Any]) -> bool:
    market = str(member.get("market") or "").strip().lower()
    if market != "crypto":
        return False
    market_type = str(member.get("market_type") or "").strip().lower()
    if market_type in {"swap", "perp", "perpetual", "future", "futures"}:
        return True
    key = str(member.get("key") or "").strip().lower()
    return key.endswith(":swap") or key.endswith("@swap")


def enrich_subscription_positioning_frames(
    bundles: Mapping[str, Mapping[str, pd.DataFrame]],
    candidates: Iterable[Mapping[str, Any]],
    manifest: Any,
    *,
    client: Optional[BinanceFuturesPositioningClient] = None,
    enricher: Optional[
        Callable[[pd.DataFrame, Mapping[str, Any], str, set[str]], pd.DataFrame]
    ] = None,
) -> dict[str, dict[str, pd.DataFrame]]:
    """Attach Binance futures positioning fields when declared by strategy subscriptions.

    Frames that already contain all requested columns are preserved untouched so
    offline fixtures and historical replay inputs are never overwritten.
    """
    required_by_freq = subscription_positioning_fields(manifest)
    output: dict[str, dict[str, pd.DataFrame]] = {
        freq: dict(frames) for freq, frames in bundles.items()
    }
    if not required_by_freq:
        return output

    members_by_key = {
        str(item.get("key") or ""): item
        for item in candidates
        if str(item.get("key") or "")
    }
    positioning_client = client if enricher is None else None

    for frequency, req_fields in required_by_freq.items():
        frames = output.get(frequency)
        if not frames:
            continue
        if frequency not in SUPPORTED_PERIOD_SECONDS:
            logger.warning(
                "Binance futures positioning unsupported for frequency=%s; leaving NaN columns",
                frequency,
            )
            for key, frame in list(frames.items()):
                enriched = frame.copy()
                for col in req_fields:
                    if col not in enriched.columns:
                        enriched[col] = np.nan
                frames[key] = enriched
            continue

        for key, frame in list(frames.items()):
            member = members_by_key.get(key)
            if member is None or not _is_crypto_swap_member(member):
                continue
            missing_fields = {col for col in req_fields if col not in frame.columns}
            if not missing_fields:
                continue
            try:
                if enricher is not None:
                    enriched = enricher(frame, member, frequency, missing_fields)
                else:
                    if positioning_client is None:
                        positioning_client = get_binance_futures_positioning_client()
                    enriched = positioning_client.enrich_ohlcv_frame(
                        frame,
                        symbol=str(member.get("symbol") or key),
                        period=frequency,
                        fields=missing_fields,
                    )
            except Exception as exc:
                logger.warning(
                    "Binance futures positioning enrichment failed for %s@%s: %s",
                    key,
                    frequency,
                    exc,
                )
                enriched = frame.copy()
            for col in missing_fields:
                if col not in enriched.columns:
                    enriched[col] = np.nan
            frames[key] = enriched
    return output


__all__ = [
    "BINANCE_FAPI_BASE_URL",
    "BinanceFuturesPositioningClient",
    "BinanceFuturesPositioningError",
    "GLOBAL_LONG_SHORT_ACCOUNT_RATIO_PATH",
    "OPEN_INTEREST_HIST_PATH",
    "POSITIONING_FIELDS",
    "SUPPORTED_PERIOD_SECONDS",
    "align_positioning_to_bars",
    "enrich_subscription_positioning_frames",
    "get_binance_futures_positioning_client",
    "normalize_binance_futures_symbol",
    "normalize_period",
    "parse_long_short_ratio_rows",
    "parse_open_interest_rows",
    "subscription_positioning_fields",
]
