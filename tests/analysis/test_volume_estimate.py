"""盤中預估全日量的比例（PROJECT_PLAN.md 第 6 節、14.4、D63）。"""

from datetime import date, datetime, time

import numpy as np
import pandas as pd
import pytest

from screener.analysis.volume_estimate import estimate_ratios, turnover_groups, within_window
from screener.config import VolumeEstimateConfig
from screener.models import DailyBar
from screener.realtime.volume_study import turnover_groups as study_turnover_groups

CONFIG = VolumeEstimateConfig(at=time(13, 10), max_gap_minutes=10, turnover_days=2, ratios_pct=(88.6, 87.6, 86.4))
DAYS = list(pd.bdate_range("2026-11-02", periods=3).date)


def bars(code: str, turnovers: list[float]) -> list[DailyBar]:
    """每天收盤 10 元，成交值 = 10 × 量。"""
    return [DailyBar(code, day, 10.0, 10.0, 10.0, 10.0, int(value / 10)) for day, value in zip(DAYS, turnovers)]


@pytest.mark.parametrize(("now", "expected"), [
    (datetime(2026, 12, 4, 13, 10, 5), True),
    (datetime(2026, 12, 4, 13, 0), True),
    (datetime(2026, 12, 4, 13, 20), True),
    (datetime(2026, 12, 4, 12, 59, 59), False),
    (datetime(2026, 12, 4, 13, 20, 1), False),
    (datetime(2026, 12, 4, 9, 30), False),
])
def test_within_window(now: datetime, expected: bool) -> None:
    assert within_window(now, CONFIG) is expected


def test_groups_rank_the_average_of_the_last_days_bars() -> None:
    histories = {
        "A": bars("A", [9e9, 100, 100]),       # 只看最後 2 根：平均 100，最小
        "B": bars("B", [200, 200, 200]),
        "C": bars("C", [300, 300, 300]),
        "D": bars("D", [400, 400, 400]),
        "E": bars("E", [500, 500, 500]),
        "F": bars("F", [600, 600, 600]),
        "G": bars("G", [700, 700])[:1],         # 只有 1 根：不分組
    }

    assert turnover_groups(histories, 2, 3) == {"A": 0, "B": 0, "C": 1, "D": 1, "E": 2, "F": 2}
    ratios = estimate_ratios(histories, CONFIG)
    assert ratios == {"A": 0.886, "B": 0.886, "C": 0.876, "D": 0.876, "E": 0.864, "F": 0.864}


def test_ties_share_the_average_rank() -> None:
    # 兩檔相同：排名都是 1.5 ÷ 2 = 0.75 → 第 3 組（和研究的 pandas rank 相同）
    histories = {"A": bars("A", [100, 100]), "B": bars("B", [100, 100])}

    assert turnover_groups(histories, 2, 3) == {"A": 2, "B": 2}


def test_no_stock_with_enough_bars() -> None:
    assert turnover_groups({"A": bars("A", [100])}, 2, 3) == {}


def test_groups_match_the_m13_study() -> None:
    # 研究（realtime/volume_study.py）以全部股票的日期聯集計算；scan 用今天以前的日 K，結果要相同
    rng = np.random.default_rng(7)
    days = list(pd.bdate_range("2026-10-01", periods=25).date)
    codes = [f"{i:04d}" for i in range(1, 12)]
    histories = {code: [DailyBar(code, day, float(c), float(c), float(c), float(c), int(v))
                        for day, c, v in zip(days, rng.uniform(10, 500, 25), rng.integers(100, 20000, 25))]
                 for code in codes}
    frames = {code: pd.DataFrame({"close": [b.close for b in history], "volume": [b.volume for b in history]},
                                 index=[b.date for b in history]) for code, history in histories.items()}
    frames = {code: pd.concat([frame, pd.DataFrame({"close": [1.0], "volume": [1]}, index=[date(2026, 11, 5)])])
              for code, frame in frames.items()}                                     # 「今天」那一列不影響分組

    study = study_turnover_groups(frames, 20, 3).loc[date(2026, 11, 5)]

    assert turnover_groups(histories, 20, 3) == {code: int(group) for code, group in study.items()}
