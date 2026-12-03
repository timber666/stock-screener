"""從 intraday.db 與 screener.db 讀出一檔股票的每個股日（DayData），供 rt-backtest、rt-volume 使用（REALTIME_PLAN.md 7.2）。

兩個資料庫都以唯讀開啟。日 K 與交易日以 screener.db 為準；當天要有 1 分 K，也要有前一交易日的日 K（昨收、參考價）。
前一交易日的 1 分 K 取 intraday.db 中該檔前一個有 K 棒的交易日（同 rt-bars）；沒有時為空（L13）。
"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

import pandas as pd

from screener.analysis.adjustment import adjust_bars, event_factors
from screener.analysis.context import bars_to_frame
from screener.data.db import SqlitePriceStore
from screener.models import StockInfo
from screener.realtime.bars import Bar
from screener.realtime.config import DaytradeConfig
from screener.realtime.daydata import DailyInfo, DayData
from screener.realtime.intraday import IntradayStore

_PRIOR_SEARCH_DAYS = 31             # 往前找前一個有 K 棒的交易日的範圍（日曆天）


@dataclass(frozen=True)
class DailyData:
    """一檔股票的日 K（未還原）、每天的調整因子與還原後的收盤價。"""

    bars: pd.DataFrame
    factors: pd.Series
    adjusted_close: pd.Series


def load_daily(store: SqlitePriceStore, code: str) -> DailyData | None:
    bars = store.get_bars(code)
    if not bars:
        return None
    frame = bars_to_frame(bars)
    events = (store.get_dividends(code), store.get_actions(code), store.get_dividend_results(code))
    return DailyData(bars=frame, factors=event_factors(frame, *events),
                     adjusted_close=adjust_bars(frame, *events)["close"])


def iter_days(stock: StockInfo, daily: DailyData, store: IntradayStore, daytrade: DaytradeConfig,
              start: date | None = None, end: date | None = None) -> Iterator[DayData]:
    """start～end（含）之間有 1 分 K、也有前一交易日日 K 的股日，由舊到新。"""
    first = start - timedelta(days=_PRIOR_SEARCH_DAYS) if start else None
    by_day: dict[date, list[Bar]] = {}
    for day_text, minute, o, h, lo, c, v, a in store.bar_rows(stock.code, first, end):
        day = date.fromisoformat(day_text)
        start_time = datetime.combine(day, time.fromisoformat(minute))
        by_day.setdefault(day, []).append(Bar(start=start_time, minutes=1, open=o, high=h, low=lo, close=c,
                                              volume=v, amount=a))
    position = {day: i for i, day in enumerate(daily.bars.index)}
    prior: list[Bar] = []
    for day in sorted(by_day):
        bars = by_day[day]
        i = position.get(day)
        if (start is None or day >= start) and i is not None and i > 0:
            yield DayData(stock=stock, day=day, bars=bars, prior=prior,
                          daily=DailyInfo(history=daily.bars.iloc[:i], factor=float(daily.factors.iloc[i])),
                          daytrade=daytrade)
        prior = bars
