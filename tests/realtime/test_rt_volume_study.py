"""D52 的研究的計算（REALTIME_PLAN.md 7.2 第 7、8 點）。每個例子的預期值都寫在測試裡，可以手算。"""

from datetime import date, datetime, time

import numpy as np
import pandas as pd
import pytest

from rt_fixtures import SESSION
from screener.realtime.bars import Bar
from screener.realtime.volume_study import (CurveHistogram, cumulative_before, cumulative_through, forward_excess,
                                            minute_grid, ratio_groups, summarize_groups, turnover_groups)

DAY = date(2026, 11, 20)


def _bar(hhmm: str, volume: int) -> Bar:
    return Bar(datetime.combine(DAY, time.fromisoformat(hhmm)), 1, 10, 10, 10, 10, volume, 10 * volume * 1000)


def test_minute_grid_is_regular_minutes_and_the_close() -> None:
    grid = minute_grid(SESSION)

    assert (grid[0], grid[-2], grid[-1], len(grid)) == (time(9, 0), time(13, 24), time(13, 30), 266)


def test_cumulative_volume_before_and_through() -> None:
    bars = [_bar("09:00", 10), _bar("09:02", 5), _bar("13:30", 20)]

    # 之前（開始時間 < cutoff）：09:00 → 0、09:01 → 10、09:03 → 15、13:25 → 15
    assert cumulative_before(bars, [time(9, 0), time(9, 1), time(9, 3), time(13, 25)]).tolist() == [0, 10, 15, 15]
    # 這一分鐘結束時（開始時間 ≤）：09:00 → 10、09:01 → 10、09:02 → 15、13:30 → 35
    assert cumulative_through(bars, [time(9, 0), time(9, 1), time(9, 2), time(13, 30)]).tolist() == [10, 10, 15, 35]


def test_ratio_groups_are_nested() -> None:
    assert ratio_groups(0.4, [1, 2, 3]) == ["< 1"]
    assert ratio_groups(2.5, [1, 2, 3]) == ["≥ 1", "≥ 2"]
    assert ratio_groups(3.0, [1, 2, 3]) == ["≥ 1", "≥ 2", "≥ 3"]


def test_turnover_groups_rank_each_day_by_previous_average() -> None:
    # 成交值（收盤 × 量）：A 每天 1、B 2、C 3；前 2 天的平均（不含當天）從第 3 天起才有 → A 組 0、B 組 1、C 組 2
    days = [date(2026, 11, d) for d in (16, 17, 18, 19)]
    bars = {code: pd.DataFrame({"close": [1.0] * 4, "volume": [v] * 4}, index=days) for code, v in
            (("A", 1), ("B", 2), ("C", 3))}

    groups = turnover_groups(bars, days=2, groups=3)

    assert groups.loc[days[:2]].isna().all().all()
    assert groups.loc[days[2]].tolist() == [0, 1, 2] and groups.loc[days[3]].tolist() == [0, 1, 2]


def test_forward_excess_subtracts_equal_weight_average() -> None:
    # A：100 → 110 → 121（每天 +10%）；B 不變 → 平均 +5%，A 超額 +5%、B −5%；最後一天沒有之後的收盤
    days = [date(2026, 11, d) for d in (18, 19, 20)]
    closes = {"A": pd.Series([100.0, 110.0, 121.0], index=days), "B": pd.Series([100.0, 100.0, 100.0], index=days)}

    excess = forward_excess(closes, [1, 2])

    assert excess[1].loc[days[0]].tolist() == pytest.approx([0.05, -0.05])
    assert excess[2].loc[days[0]].tolist() == pytest.approx([0.105, -0.105])     # A +21%、平均 +10.5%
    assert excess[1].loc[days[2]].isna().all()


def test_curve_histogram_quantiles() -> None:
    histogram = CurveHistogram(["觀察段", "驗證段"], groups=1, minutes=2)
    for ratios in ([0.2, 1.0], [0.5, 1.0], [0.8, 1.0]):
        histogram.add("觀察段", 0, np.array(ratios))

    q = histogram.quantiles([0.25, 0.5, 0.75])

    assert q[0, 0, 0].tolist() == pytest.approx([0.201, 0.501, 0.801])      # 以 0.1% 格子的上緣表示
    assert q[0, 0, 1].tolist() == [1.0, 1.0, 1.0]
    assert np.isnan(q[1, 0, 0]).all()                                          # 驗證段沒有資料


def test_summarize_groups() -> None:
    rows = pd.DataFrame({"期間": ["觀察段"] * 3, "組": ["x"] * 3, "status": ["filled", "filled", "limit_blocked"],
                         "net_s0": [0.02, -0.01, None], "excess_1d": [0.01, 0.03, 0.05]})

    (row,) = summarize_groups(rows, ["期間", "組"], ["net_s0", "excess_1d"], {"觀察段": 2}).to_dict("records")

    assert (row["檔數"], row["每天平均檔數"], row["漲停買不到"], row["勝率%"]) == (3, 1.5, 1, 50.0)
    assert row["net_s0_平均%"] == pytest.approx(0.5)
    assert row["excess_1d_平均%"] == pytest.approx(3.0)        # 之後的報酬含漲停買不到的股日
