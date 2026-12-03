"""研究與回測排除的股日（REALTIME_PLAN.md 7.2 第 4 點，L26、L27）。

手工構造：門檻 2 檔。D1 有 A、B 兩檔不一致 → D1 整天排除（A、B、C 都是）；D2 只有 A 不一致 → 只排除 A；
量的排除：上櫃（B、C）在 D2～D3。D2 的 B、C 只排除量；D1 的 C 已經全部排除，不再列只排除量。
"""

from datetime import date
from pathlib import Path

import pytest

from screener.realtime.config import VolumeExclusion
from screener.realtime.exclusions import (ALL, VOLUME, Exclusion, Exclusions, find_exclusions, load_exclusions,
                                          write_exclusions)

D1, D2, D3 = date(2022, 7, 19), date(2022, 7, 20), date(2022, 7, 21)
MARKETS = {"A": "tse", "B": "otc", "C": "otc"}
RULES = (VolumeExclusion(market="otc", start=D1, end=D3, reason="13:30 那根的量約 3 倍"),)


def _find():
    compared = [(code, day) for day in (D1, D2) for code in "ABC"]
    return find_exclusions(compared, [("A", D1), ("B", D1), ("A", D2)], 2, MARKETS, RULES)


def test_whole_days_single_mismatches_and_volume_periods() -> None:
    found = {(e.code, e.date): (e.scope, e.reason) for e in _find()}

    assert found == {
        ("A", D1): (ALL, "當天 2 檔開高低收不一致，整天排除"),
        ("B", D1): (ALL, "當天 2 檔開高低收不一致，整天排除"),
        ("C", D1): (ALL, "當天 2 檔開高低收不一致，整天排除"),
        ("A", D2): (ALL, "開高低收不一致"),
        ("B", D2): (VOLUME, "13:30 那根的量約 3 倍"),
        ("C", D2): (VOLUME, "13:30 那根的量約 3 倍"),
    }


def test_lookup_by_scope() -> None:
    exclusions = Exclusions(_find())

    assert exclusions.excluded("A", D2) and exclusions.excluded("A", D2, volume=True)
    assert not exclusions.excluded("B", D2) and exclusions.excluded("B", D2, volume=True)
    assert not exclusions.excluded("A", D3, volume=True)
    assert (exclusions.count(ALL), exclusions.count(VOLUME)) == (4, 2)


def test_csv_round_trip_and_missing_file(tmp_path: Path) -> None:
    path = tmp_path / "check" / "excluded.csv"
    write_exclusions(path, [Exclusion("A", D2, ALL, "開高低收不一致")])

    assert load_exclusions(path).excluded("A", D2)
    with pytest.raises(FileNotFoundError, match="先執行 rt-check"):
        load_exclusions(tmp_path / "none.csv")
