"""顯示用的數字格式（PROJECT_PLAN.md 10.3）。"""

import math
from decimal import ROUND_HALF_UP, Decimal

from screener.analysis.numeric import normalize


def round_half_up(value: float, digits: int) -> float:
    """四捨五入到小數 digits 位，尾數 5 一律進位（負數往遠離 0 的方向，例 -2.45 → -2.5）。

    Python 的 round 與 f-string 依二進位的實際值取捨：30.455 存成 30.45499…，會變成 30.45；
    30.175 存成 30.17500…01，會變成 30.18。先以 normalize 消除浮點誤差，再用十進位計算。
    NaN 與無限大原樣傳回。value 可以是 numpy 的浮點數（K 棒表的值），先轉成 float。
    """
    value = float(value)
    if not math.isfinite(value):
        return value
    exact = Decimal(repr(normalize(value)))
    return float(exact.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def format_number(value: float) -> str:
    """最多兩位小數並去掉多餘的 0，例：123.50 → 123.5、2370.00 → 2370、30.455 → 30.46。"""
    return f"{round_half_up(value, 2):.2f}".rstrip("0").rstrip(".")
