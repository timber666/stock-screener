"""大盤指數的狀態：趨勢、相對月線、三線排列（PROJECT_PLAN.md 14.3、D60）。只用於顯示，不影響訊號。

趨勢沿用個股的 build_context（4.1、4.2，參數為 rules.yaml 的 trend），不另寫一套。scan 與成績單（研究）
都使用這裡的計算，所以放在共用模組。
"""

import math
from collections.abc import Sequence

import pandas as pd

from screener.analysis.context import build_context
from screener.analysis.numeric import normalize
from screener.config import MarketIndexSettings, TrendConfig
from screener.models import Alignment, IndexBar, IndexQuote, IndexState, MarketIndex, StockContext, StockInfo, Trend


def index_frame(bars: Sequence[IndexBar]) -> pd.DataFrame:
    """轉成 build_context 使用的 K 棒表。指數沒有可用的成交量，填 0（趨勢與均線只用收盤）。"""
    return pd.DataFrame(
        {"open": [b.open for b in bars], "high": [b.high for b in bars], "low": [b.low for b in bars],
         "close": [b.close for b in bars], "volume": [0] * len(bars)},
        index=pd.Index([b.date for b in bars], name="date"),
    )


def index_state(index: MarketIndex, bars: Sequence[IndexBar], trend_config: TrendConfig,
                settings: MarketIndexSettings, *, change_pct: float | None,
                quote: IndexQuote | None = None) -> IndexState:
    """bars 的最後一根為今日（盤中為暫定 K 棒，等於假設現值就是收盤，D22）。"""
    ctx = _context(index, bars, trend_config, is_tentative=quote is not None)
    value = float(ctx.today["close"])
    ma = float(ctx.ma(settings.ma).iloc[-1])
    gap = None if math.isnan(ma) else normalize((value / ma - 1) * 100)
    return IndexState(index=index, value=value, change_pct=change_pct, trend=ctx.trend, ma_gap_pct=gap,
                      alignment=_alignment([float(ctx.ma(n).iloc[-1]) for n in settings.alignment_mas]), quote=quote)


def index_trend(index: MarketIndex, bars: Sequence[IndexBar], trend_config: TrendConfig) -> Trend:
    """以收盤 K 棒判斷的趨勢，最後一根為當天（成績單重算推播前的日子，RESEARCH_PLAN.md R45）。"""
    return _context(index, bars, trend_config, is_tentative=False).trend


def _context(index: MarketIndex, bars: Sequence[IndexBar], trend_config: TrendConfig, *,
             is_tentative: bool) -> StockContext:
    if not bars:
        raise ValueError(f"{index.name}指數沒有任何 K 棒")
    info = StockInfo(code=index.code, name=index.name, market=index.market, group="", subcategory=None)
    return build_context(info, index_frame(bars), trend_config, is_tentative=is_tentative)


def _alignment(values: Sequence[float]) -> Alignment | None:
    """均線由短到長：全部遞減為三線多排、全部遞增為三線空排；任一條算不出來時為 None。
    均線已在 sma 消除浮點誤差（10.3）。"""
    if any(math.isnan(v) for v in values):
        return None
    if all(a > b for a, b in zip(values, values[1:])):
        return "bull"
    if all(a < b for a, b in zip(values, values[1:])):
        return "bear"
    return None
