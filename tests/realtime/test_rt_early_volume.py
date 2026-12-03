"""早盤量的規則與規則的註冊表（REALTIME_PLAN.md 7.2 第 6、7 點）。

手算：
- 昨高 100、除息因子 0.9 → 比較的昨高 90：開盤 90.5 跳空、90 不算。
- 昨收 100、沒有事件 → 參考價 100：開盤 103 漲幅 3% 達標、102.9 不算。
- 前一交易日 1 分 K 的量合計 100；09:10 之前的累積量 150 → 1.5 倍，min_ratio 1 成立、2 不成立。
"""

from dataclasses import replace
from datetime import date, datetime, time

import numpy as np
import pandas as pd
import pytest

from conftest import REPO_CONFIG_DIR
from screener.analysis.context import build_context
from screener.config import ConfigError, TrendConfig
from screener.models import Market, StockInfo
from screener.realtime.bars import Bar
from screener.realtime.config import RuleSpec, load_daytrade_config
from screener.realtime.daydata import DailyInfo, DayData
from screener.realtime.rules import build_rules
from screener.realtime.rules.early_volume import EarlyVolume, gap_up, opening_trend
from screener.realtime.simulate import run_rule_day

DAY = date(2026, 11, 20)
PREV = date(2026, 11, 19)
STOCK = StockInfo(code="1303", name="南亞", market=Market.TSE, group="測試", subcategory=None)
TREND = TrendConfig(pivot_ma=5, lookback_days=120, bull_break_to_range=True, bear_break_to_range=True)
DAYTRADE = load_daytrade_config(REPO_CONFIG_DIR / "daytrade.yaml")


def _history(closes, highs=None) -> pd.DataFrame:
    days = pd.bdate_range(end=PREV, periods=len(closes)).date
    highs = highs if highs is not None else closes
    return pd.DataFrame({"open": closes, "high": highs, "low": closes, "close": closes, "volume": [1000] * len(closes)},
                        index=pd.Index(days, name="date"))


def _spec(**params) -> RuleSpec:
    base = {"gap": "prev_high", "checkpoint": "09:10", "min_ratio": 1.0, "trend": "any"}
    return RuleSpec(id="early_volume", enabled=True, ma_value="completed", params={**base, **params})


def _bar(day, hhmm, price, volume):
    return Bar(datetime.combine(day, time.fromisoformat(hhmm)), 1, price, price, price, price, volume,
               price * volume * 1000)


def test_gap_up_against_adjusted_previous_high_and_reference() -> None:
    ex_dividend = DailyInfo(history=_history([100.0]), factor=0.9)
    normal = DailyInfo(history=_history([100.0]), factor=1.0)

    assert gap_up(ex_dividend, 90.5, "prev_high") and not gap_up(ex_dividend, 90.0, "prev_high")
    assert gap_up(normal, 103.0, "pct", 3.0) and not gap_up(normal, 102.9, "pct", 3.0)


def test_opening_trend_uses_a_tentative_bar_at_the_open() -> None:
    rng = np.random.default_rng(7)
    closes = list(np.round(50 + np.cumsum(rng.normal(0, 0.8, 200)), 2))
    daily = DailyInfo(history=_history(closes), factor=1.0)
    open_price = closes[-1] + 1

    trend, above = opening_trend(STOCK, DAY, daily, open_price, TREND, ma=20)

    bars = pd.concat([daily.history, pd.DataFrame({"open": [open_price], "high": [open_price], "low": [open_price],
                                                   "close": [open_price], "volume": [0]},
                                                  index=pd.Index([DAY], name="date"))])
    assert trend == build_context(STOCK, bars, TREND, is_tentative=True).trend
    assert above == (open_price > np.mean([*closes[-19:], open_price]))


def test_entry_at_checkpoint_by_early_volume_ratio() -> None:
    prior = [_bar(PREV, "09:00", 100, 60), _bar(PREV, "13:30", 100, 40)]
    bars = [_bar(DAY, "09:00", 105, 100), _bar(DAY, "09:09", 106, 50), _bar(DAY, "09:10", 107, 10),
            _bar(DAY, "13:30", 108, 10)]
    day = DayData(stock=STOCK, day=DAY, bars=bars, prior=prior, daily=DailyInfo(history=_history([100.0]), factor=1.0),
                  daytrade=DAYTRADE)

    (record,) = run_rule_day(EarlyVolume(_spec(min_ratio=1.0), TREND), day, DAYTRADE.backtest)
    assert (f"{record.signal_time:%H:%M}", f"{record.entry_time:%H:%M}", record.entry_price) == ("09:10", "09:10", 107)
    assert run_rule_day(EarlyVolume(_spec(min_ratio=2.0), TREND), day, DAYTRADE.backtest) == []
    no_gap = replace(day, daily=DailyInfo(history=_history([100.0], highs=[106.0]), factor=1.0))
    assert run_rule_day(EarlyVolume(_spec(), TREND), no_gap, DAYTRADE.backtest) == []      # 開盤 105 沒有 > 昨高 106


@pytest.mark.parametrize("params, message", [
    ({"extra": 1}, "未知的欄位"),
    ({"gap": "open"}, "gap：應為"),
    ({"gap": "pct"}, "缺少 `gap_pct`"),
    ({"trend": "range_above_ma"}, "缺少 `ma`"),
    ({"checkpoint": "9點10分"}, "時間格式"),
    ({"min_ratio": "1"}, "型別不符"),
])
def test_early_volume_parameter_errors(params, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        EarlyVolume(_spec(**params), TREND)


def test_build_rules_uses_enabled_or_requested_ids() -> None:
    specs = DAYTRADE.rules

    assert build_rules(specs, TREND) == []                                   # repo 的 early_volume 沒有啟用
    (rule,) = build_rules(specs, TREND, ["early_volume"])
    assert (rule.id, rule.checkpoints, rule.ma) == ("early_volume", (time(9, 10),), 20)
    with pytest.raises(ConfigError, match="沒有這些規則"):
        build_rules(specs, TREND, ["nope"])
    with pytest.raises(ConfigError, match="沒有註冊的規則"):
        build_rules((RuleSpec("unregistered", True, "completed", {}),), TREND)
