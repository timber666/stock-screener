"""當沖回測與研究用的一個股日：當天的 1 分 K、前一交易日的 1 分 K、開盤前就知道的日 K（REALTIME_PLAN.md 7.2 第 6 點）。

規則透過 DayView 看資料：在某一根 1 分 K 走完的時刻，只看得到當天到這一根為止的 1 分 K、N 分 K 與四條線，
以及前一交易日以前的日 K（昨收、昨高、參考價與漲跌停價）。沒有前視由這個介面保證，並以測試確認。
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import cached_property
from itertools import accumulate

import pandas as pd

from screener.analysis.market import limit_prices
from screener.models import StockInfo
from screener.realtime.bars import Bar, resample
from screener.realtime.config import DaytradeConfig
from screener.realtime.lines import DayLines, day_lines


@dataclass(frozen=True)
class DailyInfo:
    """開盤前就知道的日 K（screener.db，價格未還原）。"""

    history: pd.DataFrame           # 前一交易日以前的日 K（open、high、low、close、volume），索引為日期，由舊到新
    factor: float                   # 當天的調整因子（除權息、減資；沒有事件為 1，analysis/adjustment.py）

    @property
    def prev_close(self) -> float:
        return float(self.history["close"].iloc[-1])

    @property
    def prev_high(self) -> float:
        return float(self.history["high"].iloc[-1])

    @property
    def prev_volume(self) -> int:
        """昨天日 K 的量（含零股、盤後定價、鉅額交易，D21）。"""
        return int(self.history["volume"].iloc[-1])

    @property
    def reference(self) -> float:
        """參考價 = 前一日收盤 × 當天的調整因子（PROJECT_PLAN.md 14.1）。"""
        return self.prev_close * self.factor

    @cached_property
    def limits(self) -> tuple[float, float]:
        """(漲停價, 跌停價)。"""
        return limit_prices(self.reference)


@dataclass
class DayData:
    stock: StockInfo
    day: date
    bars: list[Bar]                 # 當天的 1 分 K，依時間排序
    prior: list[Bar]                # 前一個有 K 棒的交易日的 1 分 K（沒有時為空）
    daily: DailyInfo
    daytrade: DaytradeConfig
    _lines: DayLines | None = field(default=None, repr=False)

    @property
    def code(self) -> str:
        return self.stock.code

    @property
    def open(self) -> float:
        return self.bars[0].open

    @property
    def prior_day(self) -> date | None:
        return self.prior[0].start.date() if self.prior else None

    @property
    def lines(self) -> DayLines:
        """四條線在用到時才計算。"""
        if self._lines is None:
            self._lines = day_lines(self.bars, self.prior, self.daytrade)
        return self._lines

    @cached_property
    def cumulative_volume(self) -> list[int]:
        return list(accumulate(bar.volume for bar in self.bars))

    @cached_property
    def prior_volume(self) -> int:
        """前一交易日 1 分 K 的量合計（只含一般交易，和累積量同口徑）。"""
        return sum(bar.volume for bar in self.prior)

    def view(self, index: int, moment: datetime | None = None, ma_value: str = "completed") -> "DayView":
        return DayView(self, index, moment or self.bars[index].end, ma_value)


class DayView:
    """index 那根 1 分 K 走完的時刻（moment，預設為這根的結束時間）看得到的資料。"""

    def __init__(self, day: DayData, index: int, moment: datetime, ma_value: str) -> None:
        if not 0 <= index < len(day.bars):
            raise IndexError(f"沒有第 {index} 根 1 分 K")
        if day.bars[index].end > moment:
            raise ValueError(f"{moment} 時 {day.bars[index].start:%H:%M} 那根還沒走完")
        self._day = day
        self.index = index
        self.time = moment
        self.ma_value = ma_value

    @property
    def stock(self) -> StockInfo:
        return self._day.stock

    @property
    def daily(self) -> DailyInfo:
        return self._day.daily

    @property
    def bars(self) -> Sequence[Bar]:
        """當天到這一根為止的 1 分 K。"""
        return self._day.bars[:self.index + 1]

    @property
    def bar(self) -> Bar:
        return self._day.bars[self.index]

    @property
    def open(self) -> float:
        return self._day.open

    def resampled(self, minutes: int) -> list[Bar]:
        """到這一根為止的 N 分 K；最後一根的 end 晚於 time 時還沒走完。"""
        return resample(self.bars, minutes, self._day.daytrade.session)

    def ma(self, ma_id: str) -> float | None:
        """3MA、5MA：依規則的 ma_value 用走完的值或即時值（2.4、Q12）。"""
        return self._day.lines.ma(ma_id, self.ma_value)[self.index]

    @property
    def vwap(self) -> float | None:
        return self._day.lines.vwap[self.index]

    @property
    def vp(self) -> float | None:
        return self._day.lines.vp[self.index]

    @property
    def cumulative_volume(self) -> int:
        return self._day.cumulative_volume[self.index]

    @property
    def prior_volume(self) -> int:
        return self._day.prior_volume
