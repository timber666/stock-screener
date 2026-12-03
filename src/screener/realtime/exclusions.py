"""研究與回測排除的股日（REALTIME_PLAN.md 7.2 第 4 點，L26、L27）。純函式與 CSV 的讀寫。

- 全部排除（ALL）：一天有 check.exclude_day_mismatches 檔以上開高低收不一致的日子整天排除（Shioaji 那天整個市場
  少了成交，開高低收相同的股票也可能少了），以及其他日子開高低收不一致的股日。研究與回測都不用。
- 只排除量（VOLUME）：check.volume_exclusions 的期間與市場（例：2022-07-20～10-18 的上櫃股，13:30 那根的量約 3 倍）。
  只在用到量的研究與規則排除，價格照常使用。

rt-check 檢查全部股票時寫入 excluded.csv（code、date、scope、reason），rt-backtest、rt-volume 讀取。
"""

import csv
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from screener.realtime.config import VolumeExclusion

ALL = "all"
VOLUME = "volume"
FILE_NAME = "excluded.csv"
_COLUMNS = ("code", "date", "scope", "reason")


@dataclass(frozen=True)
class Exclusion:
    code: str
    date: date
    scope: str                      # ALL 或 VOLUME
    reason: str


def find_exclusions(compared: Iterable[tuple[str, date]], mismatched: Iterable[tuple[str, date]],
                    day_threshold: int, markets: Mapping[str, str],
                    volume_exclusions: Sequence[VolumeExclusion]) -> list[Exclusion]:
    """compared：比對過的股日；mismatched：其中開高低收不一致的股日；markets：代號 → 市場（tse、otc）。

    依代號、日期排序；同一個股日只列一次（全部排除優先於只排除量）。
    """
    compared = list(compared)
    mismatched = set(mismatched)
    per_day = Counter(day for _, day in mismatched)
    whole_days = {day for day, count in per_day.items() if count >= day_threshold}
    found: dict[tuple[str, date], Exclusion] = {}
    for code, day in compared:
        if day in whole_days:
            found[code, day] = Exclusion(code, day, ALL, f"當天 {per_day[day]} 檔開高低收不一致，整天排除")
        elif (code, day) in mismatched:
            found[code, day] = Exclusion(code, day, ALL, "開高低收不一致")
        else:
            for rule in volume_exclusions:
                if markets.get(code) == rule.market and rule.start <= day <= rule.end:
                    found[code, day] = Exclusion(code, day, VOLUME, rule.reason)
                    break
    return [found[key] for key in sorted(found)]


def write_exclusions(path: Path, exclusions: Sequence[Exclusion]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(_COLUMNS)
        writer.writerows((e.code, e.date.isoformat(), e.scope, e.reason) for e in exclusions)


class Exclusions:
    """查詢一個股日要不要排除。"""

    def __init__(self, exclusions: Iterable[Exclusion]) -> None:
        self._scope = {(e.code, e.date): e.scope for e in exclusions}

    def excluded(self, code: str, day: date, *, volume: bool = False) -> bool:
        """volume=True 時（用到量的研究或規則）只排除量的股日也算。"""
        scope = self._scope.get((code, day))
        return scope == ALL or (volume and scope == VOLUME)

    def count(self, scope: str) -> int:
        return sum(1 for value in self._scope.values() if value == scope)


def load_exclusions(path: Path) -> Exclusions:
    if not path.is_file():
        raise FileNotFoundError(f"找不到 {path}：先執行 rt-check（不指定 --codes）產生排除清單（L26、L27）")
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return Exclusions(Exclusion(row["code"], date.fromisoformat(row["date"]), row["scope"], row["reason"])
                          for row in reader)
