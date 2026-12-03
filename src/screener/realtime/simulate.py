"""當沖回測的成交、出場、成本與統計（REALTIME_PLAN.md 7.2 第 6 點，L21、L22）。純函式。

成交與出場（L21）：
- 訊號在 1 分 K 走完時成立，以下一根 1 分 K 的開盤價成交（下一分鐘沒有成交時，用之後第一根有成交的）。
- 進場最晚在 last_entry 那一根；之後的訊號不進場。
- 強制平倉：exit_time 那一根（或之後第一根有成交的）的開盤價；預設 13:30，即收盤價。當天沒有那一根時，
  用最後一根的收盤價，標記 no_exit_bar（預設設定下即「沒有 13:30 那根」）。
- 規則的 exit（停損、停利的介面）回傳 True 時，在下一根的開盤平倉。
- 漲跌停：進場價等於漲停價（先買）或跌停價（先賣）時視為買不到或賣不到，不進場，另外計數；平倉價在不利方向的
  漲跌停（先買遇到跌停、先賣遇到漲停）時視為無法平倉，照該價計算並標記 cannot_close。

部位與成本（L22）：每筆以相同金額（trade_amount）計算，不取整張；手續費買賣各一次、每筆最低 min_commission；
現股當沖證交稅賣出時收。滑價：進場、平倉各往不利的方向移 n 個升降單位（不超過漲跌停價）。
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal

import pandas as pd

from screener.analysis.market import tick_size
from screener.analysis.numeric import normalize
from screener.realtime.config import BacktestSettings
from screener.realtime.daydata import DayData
from screener.realtime.rules.base import DaytradeRule, Side

FILLED = "filled"
LIMIT_BLOCKED = "limit_blocked"
EXIT_TIME = "time"              # 強制平倉
EXIT_RULE = "rule"              # 規則的出場訊號
EXIT_LAST_BAR = "last_bar"      # 沒有 exit_time 那一根，用最後一根的收盤價


@dataclass(frozen=True)
class TradeRecord:
    rule: str
    code: str
    name: str
    day: date
    side: Side
    signal_time: datetime
    status: str                     # FILLED 或 LIMIT_BLOCKED
    entry_time: datetime
    entry_price: float              # 沒有滑價的成交價
    exit_time: datetime | None = None
    exit_price: float | None = None
    exit_reason: str | None = None
    cannot_close: bool = False
    day_bars: int = 0               # 當天的 1 分 K 根數（處置股的分盤交易只有零星的幾根）
    returns: tuple[tuple[int, float, float], ...] = ()    # (滑價的升降單位, 扣成本前, 扣成本後) 的報酬


def run_rule_day(rule: DaytradeRule, day: DayData, settings: BacktestSettings) -> list[TradeRecord]:
    """一條規則在一個股日的交易。同一檔同一天最多進場 max_entries_per_day 次，持有期間不再進場。"""
    bars = day.bars
    if not bars or not rule.day_filter(day):
        return []
    records: list[TradeRecord] = []
    filled = 0
    free_from = 0                   # 這根之後（含）才能再判斷進場
    for index, moment in _evaluation_points(rule, day):
        if filled >= settings.max_entries_per_day:
            break
        if index < free_from or not rule.entry(day.view(index, moment, rule.ma_value)):
            continue
        record = simulate(day, index, moment, rule, settings)
        if record is None:
            continue
        records.append(record)
        if record.status == FILLED:
            filled += 1
            # 在那一根的開盤平倉：那一根走完時已經沒有部位，可以再判斷；用最後一根的收盤平倉時之後沒有 K 棒
            free_from = _exit_index(bars, record) + (1 if record.exit_reason == EXIT_LAST_BAR else 0)
    return records


def _evaluation_points(rule: DaytradeRule, day: DayData) -> list[tuple[int, datetime]]:
    """(1 分 K 的位置, 判斷的時刻)：每根走完時，或 checkpoints 的時刻（那時最後一根已走完的 1 分 K）。"""
    bars = day.bars
    if rule.checkpoints is None:
        return [(i, bar.end) for i, bar in enumerate(bars)]
    points = []
    for checkpoint in rule.checkpoints:
        moment = datetime.combine(day.day, checkpoint)
        done = [i for i, bar in enumerate(bars) if bar.end <= moment]
        if done:
            points.append((done[-1], moment))
    return points


def simulate(day: DayData, index: int, moment: datetime, rule: DaytradeRule,
             settings: BacktestSettings) -> TradeRecord | None:
    """index 那根走完時（moment）成立的訊號。沒有可以進場的下一根（或晚於 last_entry）時為 None。"""
    bars = day.bars
    entry_i = index + 1
    if entry_i >= len(bars) or bars[entry_i].start.time() > settings.last_entry:
        return None
    entry = bars[entry_i]
    up, down = day.daily.limits
    base = dict(rule=rule.id, code=day.code, name=day.stock.name, day=day.day, side=rule.side, signal_time=moment,
                entry_time=entry.start, entry_price=entry.open, day_bars=len(bars))
    if normalize(entry.open) == normalize(up if rule.side is Side.LONG else down):
        return TradeRecord(status=LIMIT_BLOCKED, **base)
    exit_i, reason = _exit_point(day, entry_i, rule, settings)
    if reason == EXIT_LAST_BAR:
        exit_price = bars[exit_i].close
        exit_time = bars[exit_i].end
    else:
        exit_price = bars[exit_i].open
        exit_time = bars[exit_i].start
    cannot_close = normalize(exit_price) == normalize(down if rule.side is Side.LONG else up)
    returns = tuple((n, *_returns(entry.open, exit_price, rule.side, n, (up, down), settings))
                    for n in settings.slippage_ticks)
    return TradeRecord(status=FILLED, exit_time=exit_time, exit_price=exit_price, exit_reason=reason,
                       cannot_close=cannot_close, returns=returns, **base)


def _exit_point(day: DayData, entry_i: int, rule: DaytradeRule, settings: BacktestSettings) -> tuple[int, str]:
    bars = day.bars
    forced = next((i for i in range(entry_i + 1, len(bars)) if bars[i].start.time() >= settings.exit_time), None)
    if rule.has_exit:               # 第 i 根走完時的出場訊號在第 i + 1 根的開盤平倉，最晚到強制平倉那根
        for i in range(entry_i, forced if forced is not None else len(bars) - 1):
            if rule.exit(day.view(i, None, rule.ma_value)):
                return i + 1, EXIT_RULE
    if forced is None:
        return len(bars) - 1, EXIT_LAST_BAR
    return forced, EXIT_TIME


def _exit_index(bars: Sequence, record: TradeRecord) -> int:
    assert record.exit_time is not None
    return max(i for i, bar in enumerate(bars) if bar.start <= record.exit_time)


def slipped(price: float, ticks: int, worse_up: bool, limits: tuple[float, float]) -> float:
    """往不利的方向移 ticks 個升降單位（worse_up：價格往上是不利），不超過漲跌停價。"""
    value = Decimal(repr(price))
    for _ in range(ticks):
        value = value + tick_size(value) if worse_up else value - tick_size(value - Decimal("0.000001"))
    up, down = limits
    return min(float(value), up) if worse_up else max(float(value), down)


def _returns(entry: float, exit_: float, side: Side, ticks: int, limits: tuple[float, float],
             settings: BacktestSettings) -> tuple[float, float]:
    """(扣成本前, 扣成本後) 的報酬，以進場的金額為分母。"""
    long = side is Side.LONG
    entry_price = slipped(entry, ticks, worse_up=long, limits=limits)
    exit_price = slipped(exit_, ticks, worse_up=not long, limits=limits)
    shares = settings.trade_amount / entry_price
    first = settings.trade_amount                 # 進場的金額：先買為買進金額、先賣為賣出金額
    second = shares * exit_price
    buy, sell = (first, second) if long else (second, first)
    fees = _commission(buy, settings) + _commission(sell, settings)
    tax = sell * settings.tax_pct / 100
    gross = (sell - buy) / first
    return gross, (sell - buy - fees - tax) / first


def _commission(amount: float, settings: BacktestSettings) -> float:
    return max(amount * settings.commission_pct / 100 * settings.commission_discount, settings.min_commission)


# --- 輸出與統計 -----------------------------------------------------------------

def record_row(r: TradeRecord, slippage_ticks: Sequence[int]) -> dict[str, object]:
    row: dict[str, object] = {
        "rule": r.rule, "code": r.code, "name": r.name, "date": r.day.isoformat(), "side": r.side.value,
        "signal_time": f"{r.signal_time:%H:%M}", "status": r.status, "entry_time": f"{r.entry_time:%H:%M}",
        "entry_price": r.entry_price, "exit_time": f"{r.exit_time:%H:%M}" if r.exit_time else None,
        "exit_price": r.exit_price, "exit_reason": r.exit_reason, "cannot_close": r.cannot_close,
        "day_bars": r.day_bars}
    values = {n: (gross, net) for n, gross, net in r.returns}
    for n in slippage_ticks:
        gross, net = values.get(n, (None, None))
        row[f"gross_s{n}"] = gross
        row[f"net_s{n}"] = net
    return row


def trades_frame(records: Sequence[TradeRecord], slippage_ticks: Sequence[int]) -> pd.DataFrame:
    return pd.DataFrame([record_row(r, slippage_ticks) for r in records])


def period_of(day: str, validation_start: date) -> str:
    return "驗證段" if date.fromisoformat(day) >= validation_start else "觀察段"


def entry_period(entry_time: str, bounds: Sequence[time]) -> str:
    """依進場時間分組，例：09:00～09:30、09:30～10:00 … 13:00～。"""
    t = time.fromisoformat(entry_time)
    lower = "09:00"
    for bound in bounds:
        if t < bound:
            return f"{lower}～{bound:%H:%M}"
        lower = f"{bound:%H:%M}"
    return f"{lower}～"


def summarize(trades: pd.DataFrame, by: Sequence[str], slippage_ticks: Sequence[int],
              trading_days: dict[str, int] | None = None) -> pd.DataFrame:
    """依 by 分組的統計：筆數、每天平均筆數（trading_days：分組第一個欄位的值 → 交易日數）、勝率、平均與中位數報酬。

    報酬以 % 表示；勝率以扣成本後 > 0 計算。漲跌停買不到、無法平倉、沒有平倉那根的筆數另外列出。
    """
    if trades.empty:
        return pd.DataFrame()
    rows = []
    for key, group in trades.groupby(list(by), sort=True):
        key = key if isinstance(key, tuple) else (key,)
        filled = group[group["status"] == FILLED]
        row = dict(zip(by, key))
        row["筆數"] = len(filled)
        if trading_days is not None:
            days = trading_days.get(str(key[0]), 0)
            row["每天平均筆數"] = round(len(filled) / days, 3) if days else None
        row["漲跌停買不到"] = int((group["status"] == LIMIT_BLOCKED).sum())
        row["無法平倉"] = int(filled["cannot_close"].astype(bool).sum())
        row["沒有平倉那根"] = int((filled["exit_reason"] == EXIT_LAST_BAR).sum())
        if len(filled):
            row["扣成本前平均%"] = round(filled["gross_s0"].mean() * 100, 3) if "gross_s0" in filled else None
            row["扣成本前中位數%"] = round(filled["gross_s0"].median() * 100, 3) if "gross_s0" in filled else None
            for n in slippage_ticks:
                net = filled[f"net_s{n}"]
                row[f"滑價{n}_勝率%"] = round((net > 0).mean() * 100, 1)
                row[f"滑價{n}_平均%"] = round(net.mean() * 100, 3)
                row[f"滑價{n}_中位數%"] = round(net.median() * 100, 3)
        rows.append(row)
    return pd.DataFrame(rows)
