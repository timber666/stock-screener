"""四條線的歷史值：從 1 分 K 算出每根 1 分 K 走完時的值（REALTIME_PLAN.md 7.2 第 5 點、2.4）。純函式。

- 3MA、5MA：走完的值（completed，最後一根已走完的 N 分 K 的均線）與即時值（live，正在形成的那根以這一分鐘的收盤代入）。
  均線延續前一交易日：prior 是前一個有 K 棒的交易日的 1 分 K；沒有前一交易日時不足的部分為 None（L13）。
- 均價線、VP：同 indicators 的 vwap_by_bar、volume_profile_by_bar。
- 分鐘之內的值要用逐筆成交，1 分 K 算不到：回測只在每根 1 分 K 走完時判斷（7.2 第 5 點）。
- 不存檔：回測時計算，定義改了重算即可。

做法與 rt-bars 的每分鐘明細相同（M12 和台股大學堂逐根對過），走完的值改成依時間順序掃一次。
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from screener.realtime.bars import Bar, resample
from screener.realtime.config import DaytradeConfig
from screener.realtime.indicators import live_moving_average_by_bar, moving_average, volume_profile_by_bar, vwap_by_bar


@dataclass(frozen=True)
class DayLines:
    """一個交易日每根 1 分 K 走完時的四條線，清單的位置對應當天的 1 分 K。"""

    ends: list[datetime]                        # 每根 1 分 K 走完的時間
    completed: dict[str, list[float | None]]    # 均線 id → 走完的值
    live: dict[str, list[float | None]]         # 均線 id → 即時值
    vwap: list[float | None]
    vp: list[float | None]

    def ma(self, ma_id: str, kind: str) -> list[float | None]:
        """kind：completed 或 live（daytrade.yaml 的 ma_value）。"""
        return self.completed[ma_id] if kind == "completed" else self.live[ma_id]


def day_lines(bars: Sequence[Bar], prior: Sequence[Bar], daytrade: DaytradeConfig) -> DayLines:
    """bars：當天的 1 分 K（依時間排序）；prior：前一個有 K 棒的交易日的 1 分 K（沒有時為空）。"""
    session = daytrade.session
    completed: dict[str, list[float | None]] = {}
    live: dict[str, list[float | None]] = {}
    for spec in daytrade.moving_averages:
        prior_bars = resample(prior, spec.bar_minutes, session)
        # 當天第一根走完之前，最後一根已走完的是前一交易日的最後一根（L5、L17）
        points = (moving_average(prior_bars, spec.period)[-1:]
                  + moving_average(resample(bars, spec.bar_minutes, session), spec.period, prior=prior_bars))
        values: list[float | None] = []
        last = -1
        for bar in bars:
            while last + 1 < len(points) and points[last + 1].available_at <= bar.end:
                last += 1
            values.append(points[last].value if last >= 0 else None)
        completed[spec.id] = values
        live[spec.id] = [point.value for point in
                         live_moving_average_by_bar(bars, spec.bar_minutes, spec.period, session, prior=prior_bars)]
    return DayLines(ends=[bar.end for bar in bars], completed=completed, live=live,
                    vwap=[point.value for point in vwap_by_bar(bars)],
                    vp=[point.value for point in volume_profile_by_bar(bars)])
