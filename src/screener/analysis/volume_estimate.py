"""盤中預估全日量的比例（PROJECT_PLAN.md 第 6 節、14.4、D63）。

預估全日量 = 累積量 ÷ 比例。比例依前 turnover_days 根日 K 的平均成交值（收盤 × 量，不含今天）在觀察清單的
排名分組，分組的方式和 M13 的量能曲線研究相同（RESEARCH_PLAN.md 第 8 節）：排名 ÷ 有資料的檔數，無條件進位到組。
"""

import math
from collections.abc import Mapping, Sequence
from datetime import datetime

import pandas as pd

from screener.analysis.numeric import normalize
from screener.config import VolumeEstimateConfig
from screener.models import DailyBar


def within_window(now: datetime, config: VolumeEstimateConfig) -> bool:
    """掃描時間離 config.at 不超過 max_gap_minutes 分鐘時才預估。"""
    at = datetime.combine(now.date(), config.at)
    return abs((now - at).total_seconds()) <= config.max_gap_minutes * 60


def turnover_groups(histories: Mapping[str, Sequence[DailyBar]], days: int, groups: int) -> dict[str, int]:
    """每檔的組別（0 = 成交值最小）。histories 為今天以前的日 K（由舊到新）；不足 days 根的股票不分組。"""
    averages = {code: sum(bar.close * bar.volume for bar in bars[-days:]) / days
                for code, bars in histories.items() if len(bars) >= days}
    if not averages:
        return {}
    ranks = pd.Series(averages).rank(pct=True)
    return {code: max(math.ceil(rank * groups), 1) - 1 for code, rank in ranks.items()}


def estimate_ratios(histories: Mapping[str, Sequence[DailyBar]], config: VolumeEstimateConfig) -> dict[str, float]:
    """每檔的比例（0～1）；沒有分組的股票不在結果中（直接用累積量）。"""
    groups = turnover_groups(histories, config.turnover_days, len(config.ratios_pct))
    return {code: normalize(config.ratios_pct[group] / 100) for code, group in groups.items()}
