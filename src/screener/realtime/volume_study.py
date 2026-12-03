"""D52 的兩個研究：早盤量與量能曲線的計算（REALTIME_PLAN.md 7.2 第 7 點）。純函式。

早盤量：跳空的股日，在每個 checkpoint 以「之前的 1 分 K 累積量 ÷ 前一交易日 1 分 K 的量合計」分組，
在 checkpoint 那一根的開盤進場、用回測工具算到收盤；之後再看收盤到第 1、5、20 個交易日收盤的超額報酬。
分組是巢狀的（≥ 1 倍包含 ≥ 2、≥ 3 倍），同 2026-11-07 的研究。

量能曲線：每個股日在每一分鐘結束時的累積量 ÷ 當天的全天量（1 分 K 的合計，含 13:30），依前 N 個交易日的平均成交值
每天分組；每分鐘的分布以直方圖累積（0.1% 一格），列出中位數與 25%～75%。13:10 的預估全日量 = 13:10 的累積量 ÷
該組 13:10 比例的中位數（以觀察段算出）。
"""

from collections.abc import Sequence
from datetime import date, datetime, time, timedelta

import numpy as np
import pandas as pd

from screener.realtime.bars import Bar
from screener.realtime.config import Session

BINS = 1000                     # 比例的直方圖：0～1 每 0.1% 一格


def minute_grid(session: Session) -> list[time]:
    """一般交易的每一分鐘（open～closing_call 前一分鐘）加上收盤那一分鐘。"""
    start = datetime.combine(date.min, session.open)
    end = datetime.combine(date.min, session.closing_call)
    minutes = []
    while start < end:
        minutes.append(start.time())
        start += timedelta(minutes=1)
    return [*minutes, session.close]


def cumulative_before(bars: Sequence[Bar], cutoffs: Sequence[time]) -> np.ndarray:
    """每個 cutoff 之前（開始時間 < cutoff）的 1 分 K 累積量。"""
    starts = np.array([bar.start.hour * 60 + bar.start.minute for bar in bars])
    cumulative = np.concatenate([[0], np.cumsum([bar.volume for bar in bars])])
    keys = np.array([t.hour * 60 + t.minute for t in cutoffs])
    return cumulative[np.searchsorted(starts, keys, side="left")]


def cumulative_through(bars: Sequence[Bar], minutes: Sequence[time]) -> np.ndarray:
    """每一分鐘結束時（開始時間 ≤ 這一分鐘）的累積量。"""
    starts = np.array([bar.start.hour * 60 + bar.start.minute for bar in bars])
    cumulative = np.concatenate([[0], np.cumsum([bar.volume for bar in bars])])
    keys = np.array([t.hour * 60 + t.minute for t in minutes])
    return cumulative[np.searchsorted(starts, keys, side="right")]


def ratio_groups(ratio: float, thresholds: Sequence[float]) -> list[str]:
    """巢狀的分組：< 第一個門檻，或 ≥ 每一個達到的門檻（例：2.5 → ['≥ 1', '≥ 2']）。"""
    if ratio < thresholds[0]:
        return [f"< {thresholds[0]:g}"]
    return [f"≥ {t:g}" for t in thresholds if ratio >= t]


def bucket_order(thresholds: Sequence[float]) -> list[str]:
    return ["全部", f"< {thresholds[0]:g}", *(f"≥ {t:g}" for t in thresholds)]


def turnover_groups(bars: dict[str, pd.DataFrame], days: int, groups: int) -> pd.DataFrame:
    """每個股日的分組（0 = 成交值最小）：前 days 個交易日（不含當天）的平均成交值（收盤 × 量），每天依排名分 groups 組。

    bars：代號 → 日 K（索引為日期）。不足 days 個交易日的股日為 NaN。回傳日期 × 代號。
    """
    value = pd.DataFrame({code: frame["close"] * frame["volume"] for code, frame in bars.items()})
    average = value.rolling(days, min_periods=days).mean().shift(1)
    ranks = average.rank(axis=1, pct=True)
    return np.ceil(ranks * groups).clip(lower=1) - 1


def forward_excess(adjusted_close: dict[str, pd.Series], horizons: Sequence[int]) -> dict[int, pd.DataFrame]:
    """每個 horizon：日期 × 代號的超額報酬 = 收盤到之後第 h 個交易日收盤的報酬（還原權息）− 觀察清單同期間的等權平均。

    交易日以全部股票的日期聯集為準；之後第 h 個交易日沒有收盤（停牌、資料結束）時為 NaN，也不列入平均。
    """
    closes = pd.DataFrame(adjusted_close).sort_index()
    result = {}
    for h in horizons:
        forward = closes.shift(-h) / closes - 1
        result[h] = forward.sub(forward.mean(axis=1), axis=0)
    return result


class CurveHistogram:
    """每個（期間、組別、分鐘）的累積量比例直方圖。"""

    def __init__(self, periods: Sequence[str], groups: int, minutes: int) -> None:
        self.periods = list(periods)
        self.counts = np.zeros((len(periods), groups, minutes, BINS + 1), dtype=np.int64)

    def add(self, period: str, group: int, ratios: np.ndarray) -> None:
        bins = np.clip(np.floor(ratios * BINS).astype(int), 0, BINS)
        np.add.at(self.counts[self.periods.index(period), group], (np.arange(len(ratios)), bins), 1)

    def quantiles(self, qs: Sequence[float]) -> np.ndarray:
        """(期間, 組別, 分鐘, len(qs)) 的分位數；以格子的上緣表示（0.1% 的精度）。沒有資料時為 NaN。"""
        cumulative = np.cumsum(self.counts, axis=-1)
        total = cumulative[..., -1:]
        out = np.full((*self.counts.shape[:3], len(qs)), np.nan)
        for k, q in enumerate(qs):
            index = np.argmax(cumulative >= np.maximum(total * q, 1), axis=-1)
            values = np.minimum(index + 1, BINS) / BINS
            out[..., k] = np.where(total[..., 0] > 0, values, np.nan)
        return out


def summarize_groups(rows: pd.DataFrame, by: Sequence[str], value_columns: Sequence[str],
                     trading_days: dict[str, int]) -> pd.DataFrame:
    """早盤量的分組統計：檔數、每天平均檔數、勝率（扣成本後、沒有滑價 > 0）、平均與中位數（%）。rows 已展開分組。"""
    out = []
    for key, group in rows.groupby(list(by), sort=False):
        key = key if isinstance(key, tuple) else (key,)
        row = dict(zip(by, key))
        filled = group[group["status"] == "filled"]
        row["檔數"] = len(group)
        days = trading_days.get(row.get("期間", ""), 0)
        row["每天平均檔數"] = round(len(group) / days, 2) if days else None
        row["漲停買不到"] = int((group["status"] == "limit_blocked").sum())
        if len(filled):
            row["勝率%"] = round((filled["net_s0"] > 0).mean() * 100, 1)
        for column in value_columns:
            values = (filled if column.startswith(("gross", "net")) else group)[column].dropna()
            row[f"{column}_平均%"] = round(values.mean() * 100, 3) if len(values) else None
            row[f"{column}_中位數%"] = round(values.median() * 100, 3) if len(values) else None
        out.append(row)
    return pd.DataFrame(out)
