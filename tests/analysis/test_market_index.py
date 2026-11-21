"""大盤指數的狀態（PROJECT_PLAN.md 14.3）：趨勢沿用個股的 build_context，月線與三線排列以手算驗證。"""

import pandas as pd
import pytest

from conftest import REPO_CONFIG_DIR, TEST_STOCK, load_fixture, make_bars, to_bars
from screener.analysis.context import build_context
from screener.analysis.market_index import index_state, index_trend
from screener.config import MarketIndexSettings, load_config
from screener.models import MARKET_INDICES, IndexBar, IndexQuote, Trend

CONFIG = load_config(REPO_CONFIG_DIR)
TREND = CONFIG.rules.trend
SETTINGS = MarketIndexSettings(ma=20, alignment_mas=(5, 10, 20))
TAIEX, TPEX = MARKET_INDICES


def index_bars(frame: pd.DataFrame, code: str = "TAIEX") -> list[IndexBar]:
    return [IndexBar(code, day, r.open, r.high, r.low, r.close) for day, r in zip(frame.index, frame.itertuples())]


def test_trend_is_the_same_as_for_a_stock() -> None:
    # tests/fixtures/bull_zigzag.csv：手算的轉折點為頭 116 → 123、底 98 → 104，多頭
    frame = to_bars(load_fixture("bull_zigzag"))

    state = index_state(TAIEX, index_bars(frame), TREND, SETTINGS, change_pct=None)

    assert state.trend is Trend.BULL
    assert state.trend is build_context(TEST_STOCK, frame, TREND, is_tentative=False).trend
    assert index_trend(TAIEX, index_bars(frame), TREND) is Trend.BULL


def test_ma_gap_and_bull_alignment() -> None:
    # 20 根 100 之後今日 110：MA5 = (4×100 + 110) / 5 = 102 > MA10 101 > MA20 100.5 → 三線多排；
    # 相對月線 110 / 100.5 − 1 = +9.4527%
    bars = index_bars(make_bars([100.0] * 20 + [110.0]))

    state = index_state(TAIEX, bars, TREND, SETTINGS, change_pct=10.0)

    assert state.value == 110.0 and state.change_pct == 10.0
    assert state.ma_gap_pct == pytest.approx(9.452736, abs=1e-6)
    assert state.alignment == "bull"
    assert state.quote is None


def test_bear_alignment_and_quote_is_kept() -> None:
    # 20 根 200 之後今日 190：MA5 198 < MA10 199 < MA20 199.5 → 三線空排；190 / 199.5 − 1 = −4.7619%
    bars = index_bars(make_bars([200.0] * 20 + [190.0]), "TPEx")
    quote = IndexQuote("TPEx", bars[-1].date, 195.0, 196.0, 189.0, 190.0, 200.0)

    state = index_state(TPEX, bars, TREND, SETTINGS, change_pct=-5.0, quote=quote)

    assert state.alignment == "bear"
    assert state.ma_gap_pct == pytest.approx(-4.761905, abs=1e-6)
    assert state.snapshot().trend is state.trend and state.snapshot().last == 190.0


def test_flat_index_is_on_the_ma_without_alignment() -> None:
    state = index_state(TAIEX, index_bars(make_bars([100.0] * 21)), TREND, SETTINGS, change_pct=0.0)

    assert state.ma_gap_pct == 0                    # 剛好等於月線
    assert state.alignment is None


def test_too_few_bars_give_no_ma_and_unknown_trend() -> None:
    # 不足 20 根：算不出 MA20，月線與三線排列都不顯示。一路上漲、沒碰過 MA5，沒有轉折點 → 資料不足（D23）
    bars = index_bars(make_bars([100.0 + i for i in range(11)]))

    state = index_state(TAIEX, bars, TREND, SETTINGS, change_pct=1.0)

    assert state.ma_gap_pct is None and state.alignment is None
    assert state.trend is Trend.UNKNOWN


def test_no_bars_is_an_error() -> None:
    with pytest.raises(ValueError, match="加權指數沒有任何 K 棒"):
        index_state(TAIEX, [], TREND, SETTINGS, change_pct=None)


def test_index_definitions() -> None:
    assert [(i.code, i.name, i.mis_channel) for i in MARKET_INDICES] == [("TAIEX", "加權", "tse_t00.tw"),
                                                                        ("TPEx", "櫃買", "otc_o00.tw")]
