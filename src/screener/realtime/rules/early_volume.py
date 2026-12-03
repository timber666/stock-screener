"""早盤量的條件（REALTIME_PLAN.md 7.2 第 7 點、D52；案例 2486 一詮 2026-01-23）。

- 跳空（開盤就知道）：gap = prev_high 時開盤 > 昨高；gap = pct 時開盤漲幅（相對參考價）≥ gap_pct%。
  除權息、減資日的昨高也乘上當天的調整因子，和參考價同一個基準。
- 趨勢（trend = range_above_ma）：同 2026-11-07 的研究，盤整且站上月線，用開盤當下的暫定 K 棒判斷：
  前一交易日以前的日 K 加上一根開高低收都是開盤價的 K 棒（PROJECT_PLAN.md 第 6 節），趨勢為盤整、開盤 > MA（月線）。
  暫定 K 棒的量不影響趨勢與均線，記為 0。trend = any 時不限趨勢。
- 早盤量（checkpoint 的時刻判斷）：checkpoint 之前的 1 分 K 累積量 ÷ 前一交易日 1 分 K 的量合計 ≥ min_ratio。
  進場在 checkpoint 那一根（之後第一根有成交的）的開盤價（L21）。
"""

from collections.abc import Mapping
from datetime import date
from typing import Any

import pandas as pd

from screener.analysis.context import build_context
from screener.analysis.indicators import sma
from screener.analysis.numeric import normalize
from screener.config import ConfigError, TrendConfig
from screener.models import StockInfo, Trend
from screener.realtime.daydata import DailyInfo, DayData, DayView
from screener.realtime.rules.base import DaytradeRule, Side, param, register, time_param

GAPS = ("prev_high", "pct")
TRENDS = ("range_above_ma", "any")


def gap_up(daily: DailyInfo, open_price: float, gap: str, gap_pct: float | None = None) -> bool:
    if gap == "prev_high":
        return normalize(open_price) > normalize(daily.prev_high * daily.factor)
    return normalize(open_price / daily.reference - 1) >= normalize((gap_pct or 0) / 100)


def opening_trend(stock: StockInfo, day: date, daily: DailyInfo, open_price: float, trend: TrendConfig,
                  ma: int) -> tuple[Trend, bool]:
    """開盤當下的暫定 K 棒（開高低收都是開盤價）判斷的（趨勢, 開盤 > MA）。日 K 不還原，同 13:10 的 scan。"""
    keep = trend.lookback_days + max(trend.pivot_ma, ma) + 5      # 均線與轉折點的計算區間以外的日 K 不影響結果
    tentative = pd.DataFrame({"open": [open_price], "high": [open_price], "low": [open_price], "close": [open_price],
                              "volume": [0]}, index=pd.Index([day], name="date"))
    bars = pd.concat([daily.history.tail(keep), tentative])
    context = build_context(stock, bars, trend, is_tentative=True)
    average = sma(bars["close"], ma).iloc[-1]
    above = bool(pd.notna(average) and normalize(open_price) > normalize(float(average)))
    return context.trend, above


@register
class EarlyVolume(DaytradeRule):
    id = "early_volume"
    side = Side.LONG
    uses_volume = True

    def configure(self, params: Mapping[str, Any]) -> None:
        allowed = {"gap", "gap_pct", "checkpoint", "min_ratio", "trend", "ma"}
        unknown = sorted(set(params) - allowed)
        if unknown:
            raise ConfigError(f"daytrade.yaml > rules > {self.id} > params：未知的欄位 {', '.join(unknown)}")
        self.gap = param(params, "gap", str, self.id)
        if self.gap not in GAPS:
            raise ConfigError(f"daytrade.yaml > rules > {self.id} > params > gap：應為 {'、'.join(GAPS)}")
        self.gap_pct = param(params, "gap_pct", float, self.id) if self.gap == "pct" else None
        self.checkpoints = (time_param(params, "checkpoint", self.id),)
        self.min_ratio = param(params, "min_ratio", float, self.id)
        self.trend = param(params, "trend", str, self.id)
        if self.trend not in TRENDS:
            raise ConfigError(f"daytrade.yaml > rules > {self.id} > params > trend：應為 {'、'.join(TRENDS)}")
        self.ma = param(params, "ma", int, self.id) if self.trend == "range_above_ma" else 0

    def day_filter(self, day: DayData) -> bool:
        if not gap_up(day.daily, day.open, self.gap, self.gap_pct):
            return False
        if self.trend == "any":
            return True
        trend, above = opening_trend(day.stock, day.day, day.daily, day.open, self.trend_config, self.ma)
        return trend is Trend.RANGE and above

    def entry(self, view: DayView) -> bool:
        prior = view.prior_volume
        return prior > 0 and normalize(view.cumulative_volume / prior) >= normalize(self.min_ratio)
