"""四條線的歷史值（REALTIME_PLAN.md 7.2 第 5 點）。

預期值：rt-bars 的每分鐘明細（M12 和台股大學堂逐根對過，2.3）；台股大學堂的案例見
tests/fixtures/realtime/ticks_tw_university.csv 的開頭（3MA 09:00 那根 =（56.3 ＋ 56.5 ＋ 57.0）÷ 3 = 56.60）。
"""

from datetime import date, time

import pytest

from conftest import REPO_CONFIG_DIR
from rt_fixtures import SESSION, load_trades
from screener.jobs.rt_bars import _minute_rows
from screener.realtime.bars import build_bars, session_trades
from screener.realtime.config import load_daytrade_config
from screener.realtime.lines import day_lines

FRIDAY = date(2026, 11, 13)
MONDAY = date(2026, 11, 16)


@pytest.fixture(scope="module")
def daytrade():
    return load_daytrade_config(REPO_CONFIG_DIR / "daytrade.yaml")


def _one_minute(name: str):
    today, previous = load_trades(name, MONDAY, prev_day=FRIDAY)
    return (build_bars(session_trades(today, MONDAY, SESSION).included, 1, SESSION),
            build_bars(session_trades(previous, FRIDAY, SESSION).included, 1, SESSION))


@pytest.mark.parametrize("name", ["ticks_tw_university", "ticks_basic", "ticks_vp"])
def test_same_values_as_rt_bars(daytrade, name: str) -> None:
    bars, prior = _one_minute(name)

    lines = day_lines(bars, prior, daytrade)
    rows = _minute_rows(bars, None, prior, daytrade)

    assert lines.ends == [bar.end for bar in bars]
    for i, row in enumerate(rows):
        for spec in daytrade.moving_averages:
            assert lines.completed[spec.id][i] == row[f"{spec.id}_known"], (spec.id, row["start"])
            assert lines.live[spec.id][i] == row[f"{spec.id}_live"], (spec.id, row["start"])
        assert (lines.vwap[i], lines.vp[i]) == (row["vwap"], row["vp"])


def test_completed_value_waits_for_the_bar_to_finish(daytrade) -> None:
    bars, prior = _one_minute("ticks_tw_university")
    lines = day_lines(bars, prior, daytrade)
    ma3 = dict(zip((bar.start.time() for bar in bars), lines.ma("ma3", "completed")))
    live = dict(zip((bar.start.time() for bar in bars), lines.ma("ma3", "live")))

    # 這份資料今天第一筆成交在 09:02：09:02 那根走完（09:03）時，09:00 那根 3 分 K 也走完
    assert min(ma3) == time(9, 2)
    assert ma3[time(9, 2)] == pytest.approx(56.6)
    assert live[time(9, 2)] == pytest.approx(56.6)                # 走完時即時值等於走完的值
    assert ma3[time(9, 4)] == pytest.approx(56.6)                 # 09:03 那根 3 分 K 到 09:06 才走完，仍是 56.6
    assert live[time(9, 4)] == pytest.approx((56.5 + 57.0 + 56.9) / 3)   # 即時值以 09:04 的收盤 56.9 代入


def test_without_previous_day_too_few_bars_are_none(daytrade) -> None:
    bars, _ = _one_minute("ticks_tw_university")

    lines = day_lines(bars, [], daytrade)

    assert lines.completed["ma3"][0] is None and lines.live["ma3"][0] is None    # L13：不畫、規則不成立
    assert lines.completed["ma5"][0] is None
    assert lines.vwap[0] is not None and lines.vp[0] == bars[0].close
