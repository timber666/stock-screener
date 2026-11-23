"""顯示用的數字格式（PROJECT_PLAN.md 10.3）。"""

import math

import numpy as np
import pytest

from screener.formatting import format_number, round_half_up


@pytest.mark.parametrize(
    ("value", "digits", "expected"),
    [
        (30.455, 2, 30.46),         # 二進位存成 30.45499…，round 會變成 30.45（6233 旺玖 2026-11-23 的 MA20）
        (30.175, 2, 30.18),         # 二進位存成 30.17500…01，原本就會進位
        (2.125, 2, 2.13),           # 二進位剛好是 2.125，round 取偶數變成 2.12
        (0.25, 1, 0.3),
        (12.5, 0, 13.0),
        (-2.45, 1, -2.5),           # 負數往遠離 0 的方向
        ((20.49 / 20 - 1) * 100, 1, 2.5),   # 算出 2.44999…877：先消除浮點誤差，再四捨五入
        (0.1 + 0.2, 2, 0.3),
        (2.444, 2, 2.44),
        (-0.04, 1, 0.0),
    ],
)
def test_round_half_up(value: float, digits: int, expected: float) -> None:
    assert round_half_up(value, digits) == expected


def test_round_half_up_passes_nan_and_infinity_through() -> None:
    assert math.isnan(round_half_up(float("nan"), 2))
    assert round_half_up(float("inf"), 2) == float("inf")


def test_round_half_up_accepts_numpy_floats() -> None:
    # K 棒表的值是 numpy.float64，repr 為「np.float64(30.455)」
    assert round_half_up(np.float64(30.455), 2) == 30.46
    assert format_number(np.float64(123.5)) == "123.5"


@pytest.mark.parametrize(
    ("value", "expected"),
    [(123.50, "123.5"), (2370.0, "2370"), (24.05, "24.05"), (30.455, "30.46"), (30.175, "30.18"),
     (26.67, "26.67"), (0.005, "0.01"), (99.995, "100")],
)
def test_format_number(value: float, expected: str) -> None:
    assert format_number(value) == expected
