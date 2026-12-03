"""當沖回測的成交、出場、成本與統計（REALTIME_PLAN.md 7.2 第 6、8 點，L21、L22）。

手算的預期值（repo 的 daytrade.yaml：手續費 0.1425% × 0.28、最低 20 元、證交稅 0.15%、每筆 100,000 元）：
- 先買 100 → 101，不含滑價：買 100,000、賣 101,000；手續費 39.9 ＋ 40.299，稅 151.5；
  扣成本前 1%，扣成本後（1,000 − 39.9 − 40.299 − 151.5）÷ 100,000 = 0.768301%。
- 每筆 10,000 元時手續費都是最低 20 元：（100 − 20 − 20 − 15.15）÷ 10,000 = 0.4485%。
- 滑價（50～100 元的升降單位 0.1）：先買 60 → 61，1 個單位為 60.1 → 60.9，2 個單位為 60.2 → 60.8。
- 漲跌停：昨收 100、沒有事件 → 110／90；除息使參考價為 95（因子 0.95）→ 104.5／85.5。
"""

import dataclasses
from datetime import date, datetime, time

import pandas as pd
import pytest

from conftest import REPO_CONFIG_DIR
from screener.config import TrendConfig
from screener.models import Market, StockInfo
from screener.realtime.bars import Bar
from screener.realtime.config import RuleSpec, load_daytrade_config
from screener.realtime.daydata import DailyInfo, DayData
from screener.realtime.rules.base import DaytradeRule, Side
from screener.realtime.simulate import (EXIT_LAST_BAR, EXIT_RULE, EXIT_TIME, FILLED, LIMIT_BLOCKED, entry_period,
                                        period_of, run_rule_day, simulate, slipped, summarize, trades_frame)

DAY = date(2026, 11, 20)
PREV = date(2026, 11, 19)
STOCK = StockInfo(code="1303", name="南亞", market=Market.TSE, group="測試", subcategory=None)
TREND = TrendConfig(pivot_ma=5, lookback_days=120, bull_break_to_range=True, bear_break_to_range=True)
DAYTRADE = load_daytrade_config(REPO_CONFIG_DIR / "daytrade.yaml")
SETTINGS = DAYTRADE.backtest


def bars_of(rows, day=DAY):
    """rows：(HH:MM, 開, 高, 低, 收, 量)。"""
    return [Bar(start=datetime.combine(day, time.fromisoformat(t)), minutes=1, open=o, high=h, low=lo, close=c,
                volume=v, amount=c * v * 1000) for t, o, h, lo, c, v in rows]


def flat(times, price=100.0, volume=10):
    return [(t, price, price, price, price, volume) for t in times]


def make_day(rows, prev_close=100.0, factor=1.0, prior_rows=None) -> DayData:
    history = pd.DataFrame({"open": [prev_close], "high": [prev_close], "low": [prev_close], "close": [prev_close],
                            "volume": [1000]}, index=pd.Index([PREV], name="date"))
    prior = bars_of(prior_rows, PREV) if prior_rows else []
    return DayData(stock=STOCK, day=DAY, bars=bars_of(rows), prior=prior,
                   daily=DailyInfo(history=history, factor=factor), daytrade=DAYTRADE)


class AtMinutes(DaytradeRule):
    """測試用：在指定的 1 分 K 走完時進場；exit_at 的那根走完時出場。"""

    id = "test_at"
    side = Side.LONG

    def __init__(self, minutes, side=Side.LONG, exit_at=(), checkpoints=None, ma_value="completed"):
        self.minutes = {time.fromisoformat(m) for m in minutes}
        self.exit_minutes = {time.fromisoformat(m) for m in exit_at}
        self.side = side
        self.checkpoints = checkpoints
        super().__init__(RuleSpec(id=self.id, enabled=True, ma_value=ma_value, params={}), TREND)

    def entry(self, view):
        return view.bar.start.time() in self.minutes

    def exit(self, view):
        return view.bar.start.time() in self.exit_minutes


def test_fill_at_next_bar_open_even_after_minutes_without_trades() -> None:
    day = make_day([("09:00", 100, 100, 100, 100, 5), ("09:01", 100, 101, 100, 101, 5),
                    ("09:05", 101.5, 102, 101, 102, 5), *flat(["13:30"], 103)])

    (record,) = run_rule_day(AtMinutes(["09:01"]), day, SETTINGS)

    assert (record.status, f"{record.signal_time:%H:%M}", f"{record.entry_time:%H:%M}") == (FILLED, "09:02", "09:05")
    assert record.entry_price == 101.5
    assert (record.exit_reason, record.exit_price, f"{record.exit_time:%H:%M}") == (EXIT_TIME, 103, "13:30")


def test_last_entry_bar() -> None:
    rows = flat(["13:22", "13:23", "13:24", "13:30"])
    assert simulate(make_day(rows), 1, datetime.combine(DAY, time(13, 24)), AtMinutes([]), SETTINGS) is not None
    # 13:24 那根走完時的訊號，下一根是 13:30（收盤集合競價之後），不進場
    assert simulate(make_day(rows), 2, datetime.combine(DAY, time(13, 25)), AtMinutes([]), SETTINGS) is None


def test_without_closing_bar_exit_at_last_close_and_flag() -> None:
    day = make_day([*flat(["09:00", "09:01"]), ("13:20", 100, 100, 99, 99.5, 3)])

    (record,) = run_rule_day(AtMinutes(["09:00"]), day, SETTINGS)

    assert (record.exit_reason, record.exit_price, f"{record.exit_time:%H:%M}") == (EXIT_LAST_BAR, 99.5, "13:21")


def test_limit_up_entry_is_blocked_and_counted() -> None:
    day = make_day([*flat(["09:00"]), ("09:01", 110, 110, 110, 110, 50), *flat(["13:30"], 110)])

    records = run_rule_day(AtMinutes(["09:00"]), day, SETTINGS)

    assert [r.status for r in records] == [LIMIT_BLOCKED]
    assert records[0].returns == ()
    short = run_rule_day(AtMinutes(["09:00"], side=Side.SHORT), day, SETTINGS)
    assert [r.status for r in short] == [FILLED]           # 先賣遇到漲停可以賣


def test_cannot_close_at_adverse_limit_is_flagged() -> None:
    day = make_day([*flat(["09:00", "09:01"]), ("13:30", 90, 90, 90, 90, 50)])

    (record,) = run_rule_day(AtMinutes(["09:00"]), day, SETTINGS)

    assert record.cannot_close and record.exit_price == 90
    gross = dict((n, g) for n, g, _ in record.returns)
    assert gross[0] == pytest.approx(-0.10)                 # 照跌停價計算


def test_ex_dividend_day_uses_reference_price_for_limits() -> None:
    day = make_day([*flat(["09:00"], 95), ("09:01", 104.5, 104.5, 104.5, 104.5, 9), *flat(["13:30"], 104.5)],
                   factor=0.95)

    assert day.daily.limits == (104.5, 85.5)
    assert [r.status for r in run_rule_day(AtMinutes(["09:00"]), day, SETTINGS)] == [LIMIT_BLOCKED]


def test_costs_and_minimum_commission() -> None:
    day = make_day([*flat(["09:00", "09:01"]), ("13:30", 101, 101, 101, 101, 9)])

    (record,) = run_rule_day(AtMinutes(["09:00"]), day, SETTINGS)
    n, gross, net = record.returns[0]
    assert (n, gross) == (0, pytest.approx(0.01))
    assert net == pytest.approx(0.00768301)

    small = dataclasses.replace(SETTINGS, trade_amount=10000, slippage_ticks=(0,))
    (record,) = run_rule_day(AtMinutes(["09:00"]), day, small)
    assert record.returns[0][2] == pytest.approx(0.004485)


def test_three_slippages_move_against_the_trade() -> None:
    day = make_day([*flat(["09:00", "09:01"], 60), ("13:30", 61, 61, 61, 61, 9)], prev_close=60)

    (record,) = run_rule_day(AtMinutes(["09:00"]), day, SETTINGS)

    gross = {n: g for n, g, _ in record.returns}
    assert gross[0] == pytest.approx(61 / 60 - 1)
    assert gross[1] == pytest.approx(60.9 / 60.1 - 1)
    assert gross[2] == pytest.approx(60.8 / 60.2 - 1)
    assert slipped(109.5, 2, worse_up=True, limits=(110.0, 90.0)) == 110.0      # 不超過漲停價
    assert slipped(100.0, 1, worse_up=False, limits=(110.0, 90.0)) == 99.9      # 100 往下的升降單位是 0.1


def test_short_side_returns() -> None:
    day = make_day([*flat(["09:00", "09:01"]), ("13:30", 99, 99, 99, 99, 9)])

    (record,) = run_rule_day(AtMinutes(["09:00"], side=Side.SHORT), day, SETTINGS)

    n, gross, net = record.returns[0]
    assert gross == pytest.approx(0.01)                     # 先賣 100、買回 99
    # 賣 100,000（稅 150、手續費 39.9）、買回 99,000（手續費 39.501）
    assert net == pytest.approx((1000 - 39.9 - 39.501 - 150) / 100000)


def test_one_entry_per_day_and_rule_exit_allows_reentry() -> None:
    rows = flat(["09:00", "09:01", "09:02", "09:03", "09:04", "13:30"])
    every = ["09:00", "09:01", "09:02", "09:03"]

    assert len(run_rule_day(AtMinutes(every), make_day(rows), SETTINGS)) == 1
    twice = dataclasses.replace(SETTINGS, max_entries_per_day=2)
    records = run_rule_day(AtMinutes(every, exit_at=["09:01"]), make_day(rows), twice)
    # 09:00 走完的訊號在 09:01 進場；09:01 走完出場訊號，09:02 開盤平倉；09:02 走完再進場（09:03）
    assert [(f"{r.entry_time:%H:%M}", f"{r.exit_time:%H:%M}", r.exit_reason) for r in records] == [
        ("09:01", "09:02", EXIT_RULE), ("09:03", "13:30", EXIT_TIME)]


def test_checkpoint_uses_last_finished_bar_and_enters_at_the_checkpoint() -> None:
    day = make_day([*flat(["09:00", "09:07"]), ("09:12", 101, 101, 101, 101, 5), *flat(["13:30"])])
    rule = AtMinutes(["09:07"], checkpoints=(time(9, 10),))

    (record,) = run_rule_day(rule, day, SETTINGS)

    assert (f"{record.signal_time:%H:%M}", f"{record.entry_time:%H:%M}", record.entry_price) == ("09:10", "09:12", 101)


class AboveVwap(DaytradeRule):
    id = "test_vwap"
    side = Side.LONG

    def __init__(self):
        super().__init__(RuleSpec(id=self.id, enabled=True, ma_value="completed", params={}), TREND)

    def entry(self, view):
        return view.vwap is not None and view.bar.close > view.vwap and len(view.bars) == view.index + 1


def test_no_look_ahead_later_bars_do_not_change_earlier_signals() -> None:
    rows = [("09:00", 100, 100, 100, 100, 10), ("09:01", 100, 100, 99, 99, 10), ("09:02", 99, 101, 99, 101, 10),
            ("09:03", 101, 101, 100, 100, 10), ("09:04", 100, 100, 100, 100, 10), *flat(["13:30"])]
    changed = rows[:4] + [("09:04", 90, 120, 80, 120, 999), ("13:30", 50, 50, 50, 50, 999)]
    settings = dataclasses.replace(SETTINGS, max_entries_per_day=5)

    original = run_rule_day(AboveVwap(), make_day(rows), settings)
    altered = run_rule_day(AboveVwap(), make_day(changed), settings)

    assert [(r.signal_time, r.entry_time, r.entry_price) for r in original][:1] == \
           [(r.signal_time, r.entry_time, r.entry_price) for r in altered][:1]
    assert f"{original[0].signal_time:%H:%M}" == "09:03"      # 09:02 那根收 101 > 均價線


def test_moving_average_completed_or_live_and_previous_day() -> None:
    prior_rows = [(f"13:{m:02d}", 100, 100, 100, 100, 1) for m in range(10, 25)] + [("13:30", 100, 100, 100, 100, 1)]
    day = make_day([("09:00", 103, 103, 103, 103, 1), ("09:01", 106, 106, 106, 106, 1)], prior_rows=prior_rows)
    empty_prior = make_day([("09:00", 103, 103, 103, 103, 1)])

    # 09:00 走完：3 分 K 的 09:00 那根還沒走完 → 走完的值是前一交易日最後一根的 3MA（100）；即時值以 103 代入
    assert day.view(0, ma_value="completed").ma("ma3") == pytest.approx(100.0)
    assert day.view(0, ma_value="live").ma("ma3") == pytest.approx((100 + 100 + 103) / 3)
    assert empty_prior.view(0, ma_value="live").ma("ma3") is None       # 沒有前一交易日：不足 3 根（L13）


def test_trades_frame_and_summary_by_period() -> None:
    day = make_day([*flat(["09:00", "09:01"]), ("13:30", 101, 101, 101, 101, 9)])
    records = run_rule_day(AtMinutes(["09:00"]), day, SETTINGS)
    early = dataclasses.replace(records[0], day=date(2024, 3, 1))
    frame = trades_frame([early, *records], SETTINGS.slippage_ticks)
    frame["期間"] = [period_of(d, SETTINGS.validation_start) for d in frame["date"]]

    summary = summarize(frame, ["期間"], SETTINGS.slippage_ticks, {"觀察段": 4, "驗證段": 2})

    assert list(summary["期間"]) == ["觀察段", "驗證段"]
    assert list(summary["筆數"]) == [1, 1]
    assert list(summary["每天平均筆數"]) == [0.25, 0.5]
    assert summary["滑價0_平均%"].tolist() == pytest.approx([0.768, 0.768], abs=1e-3)
    assert entry_period("09:15", SETTINGS.entry_periods) == "09:00～09:30"
    assert entry_period("13:10", SETTINGS.entry_periods) == "13:00～"
