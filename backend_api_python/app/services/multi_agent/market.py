"""BTC readings that warn about risk: spot ETF flows and one exchange's perpetual futures.

Public pages without a key. Every reading carries its source and time; one that is old or failed says so and is never
filled in. Nothing here trades: the desk's analyst and risk officer read these numbers, and the notices warn about extremes.
"""
from __future__ import annotations

import html
import re
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.services.multi_agent.common import rows
from app.utils.cache import CacheManager
from app.utils.logger import get_logger
from app.utils.market_http import public_get

logger = get_logger(__name__)

HOUR, DAY = 3600, 86400
BEIJING = ZoneInfo("Asia/Shanghai")
KEEP = 7 * DAY  # the last good reading stays visible, marked as old


def get(url, **params):
    response = public_get(url, params=params, headers={"User-Agent": "market-data-reader/1.0"}, timeout=15)  # Farside refuses a bare browser name
    response.raise_for_status()
    return response


def amount(text):
    """Farside writes outflows in brackets: (1,234.5) is -1234.5."""
    return float(text.strip("()").replace(",", "")) * (-1 if text.startswith("(") else 1)


def parse_etf(page):
    """Daily net flow of all US spot BTC ETFs in USD millions, from days that every fund has reported."""
    days, pending = [], None
    for row in re.findall(r"<tr.*?</tr>", page, re.S):
        cells = [html.unescape(re.sub(r"<[^>]+>", "", cell)).strip() for cell in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)]
        try:
            day = datetime.strptime(cells[0], "%d %b %Y").replace(tzinfo=timezone.utc)
        except (IndexError, ValueError):
            continue
        if "-" in cells or "" in cells:  # until the funds report, the page shows a total of 0.0 that is not a flow
            pending = f"{day:%Y-%m-%d}"
            continue
        *funds, total = map(amount, cells[1:])
        if not funds or abs(sum(funds) - total) > 1:
            raise RuntimeError(f"the funds of {day:%Y-%m-%d} do not add up to the total")
        days.append((day, total))
    if not days:
        raise RuntimeError("no complete day on the page")
    days = sorted(days)[-5:]
    last = days[-1][0]
    return {"as_of": int(last.timestamp()) + 20 * HOUR, "day": f"{last:%Y-%m-%d}", "net_flow_musd": days[-1][1],
            "last_days_musd": {f"{day:%Y-%m-%d}": total for day, total in days}, "sum_last_days_musd": round(sum(t for _, t in days), 1),
            "not_yet_published": pending if pending and pending > f"{last:%Y-%m-%d}" else None}


def parse_futures(stats):
    """The state of Gate's BTC_USDT perpetual from its hourly rows; the newest row is the running hour."""
    by_hour = {int(row["time"]): row for row in stats}
    end = max(by_hour)
    hours = [by_hour[end - i * HOUR] for i in range(25)]  # a gap raises: a partial day must not pass for 24 hours
    now, before = hours[0], hours[-1]
    return {"as_of": end, "funding_rate_pct_8h": round(float(now["last_funding_rate"]) * 100, 4),
            "open_interest_usd": round(float(now["open_interest_usd"])),
            # In contracts, so that a price move alone does not look like new positions.
            "open_interest_change_24h_pct": round((float(now["open_interest"]) / float(before["open_interest"]) - 1) * 100, 1),
            "long_short_account_ratio": round(float(now["lsr_account"]), 2),
            "liquidated_longs_24h_usd": round(sum(float(row["long_liq_usd"]) for row in hours[:-1])),
            "liquidated_shorts_24h_usd": round(sum(float(row["short_liq_usd"]) for row in hours[:-1]))}


def fetch_etf():
    return parse_etf(get("https://farside.co.uk/btc/").text)


def fetch_futures():
    return parse_futures(get("https://api.gateio.ws/api/v4/futures/usdt/contract_stats", contract="BTC_USDT", interval="1h", limit=25).json())


# name: (fetch, seconds between reads, oldest as_of that is still current, source). Five days cover a long weekend.
SOURCES = {"etf": (fetch_etf, HOUR // 2, 5 * DAY, "Farside Investors"),
           "futures": (fetch_futures, 300, 2 * HOUR, "Gate BTC_USDT perpetual, this exchange only")}


def refresh():
    """Read each source that is due. A failure keeps the last good reading, whose age then shows."""
    cache = CacheManager()
    for name, (fetch, every, _, _) in SOURCES.items():
        old, now = cache.get(f"agent-desk:{name}") or {}, int(time.time())
        if now - old.get("tried_at", 0) < every:
            continue
        try:
            new = {"data": fetch(), "read_at": now}
        except Exception as error:
            logger.warning("Market reading failed: %s: %s", name, error)
            new = old
        cache.set(f"agent-desk:{name}", {**new, "tried_at": now}, KEEP)


def readings(now):
    """The latest readings with status ok, stale (old, or not read again for a while) or missing."""
    out = {}
    for name, (_, every, limit, source) in SOURCES.items():
        kept = CacheManager().get(f"agent-desk:{name}") or {}
        data = kept.get("data")
        if not data:
            out[name] = {"status": "missing", "source": source}
            continue
        current = now - data["as_of"] <= limit and now - kept["read_at"] <= 12 * every
        out[name] = {"status": "ok" if current else "stale", "source": source, "read_at": kept["read_at"], **data}
    return out


def for_agents(now):
    """Ages instead of epoch times, which models misread."""
    return {name: {"hours_ago": round((now - r["as_of"]) / HOUR, 1), **{k: v for k, v in r.items() if k not in ("as_of", "read_at")}}
            if "as_of" in r else r for name, r in readings(now).items()}


# Extremes, set on the year before 2026-12: each was passed on roughly 3-12% of days; such funding was rarer still.
ETF_MUSD, FUNDING_PCT, INTEREST_PCT, LIQUIDATED_USD = 500, 0.05, 10, 30_000_000


def warnings(now):
    """Extremes in current readings as (event, days it counts as the same event, title, text). ETF days name themselves."""
    found, r = [], readings(now)
    etf, futures = r["etf"], r["futures"]
    if etf["status"] == "ok" and now - etf["as_of"] <= 2 * DAY and abs(etf["net_flow_musd"]) >= ETF_MUSD:
        flow = etf["net_flow_musd"]
        found.append((f"etf:{etf['day']}", KEEP // DAY, f"BTC 现货 ETF 大额净流{'入' if flow > 0 else '出'}：{abs(flow) / 100:.1f} 亿美元",
                      f"{etf['day']} 全天合计，最近 {len(etf['last_days_musd'])} 个交易日合计 {etf['sum_last_days_musd'] / 100:+.1f} 亿美元。来源 Farside。"))
    if futures["status"] == "ok":
        origin = f"来源 Gate 永续，只含这一家，{datetime.fromtimestamp(futures['as_of'], BEIJING):%m-%d %H:%M} 起这一小时的数据。"
        rate, change = futures["funding_rate_pct_8h"], futures["open_interest_change_24h_pct"]
        if abs(rate) >= FUNDING_PCT:
            found.append((f"funding:{'long' if rate > 0 else 'short'}", 7, f"BTC 资金费率过{'高' if rate > 0 else '低'}：每 8 小时 {rate:+.3f}%",
                          f"{'多' if rate > 0 else '空'}头拥挤，容易被反向挤压。{origin}"))
        if abs(change) >= INTEREST_PCT:
            found.append((f"interest:{'up' if change > 0 else 'down'}", 2, f"BTC 合约持仓 24 小时{'增加' if change > 0 else '减少'} {abs(change):.0f}%",
                          f"{'杠杆快速堆积' if change > 0 else '杠杆快速撤离'}，波动可能变大。{origin}"))
        for side, name in (("longs", "多头"), ("shorts", "空头")):
            if futures[f"liquidated_{side}_24h_usd"] >= LIQUIDATED_USD:
                found.append((f"liquidated:{side}", 2, f"BTC {name}大额爆仓：24 小时 {futures[f'liquidated_{side}_24h_usd'] / 1e4:,.0f} 万美元",
                              f"全市场更多。{origin}"))
    return found


def view(uid, now):
    """For the Jarvis HUD: the readings, and which news feeds the desk could not read in its last round."""
    last = rows("""SELECT started_at AS at, said->'news'->'failed_feeds' AS failed FROM qd_agent_desk_rounds
                   WHERE user_id = %s AND said->'news'->'failed_feeds' IS NOT NULL ORDER BY id DESC LIMIT 1""", uid)
    return {"readings": readings(now), "feeds": last[0] if last else None}
