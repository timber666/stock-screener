"""當沖規則的介面與註冊表（REALTIME_PLAN.md 7.2 第 6 點；做法同 PROJECT_PLAN.md 10.2）。

每條規則以 id 註冊；daytrade.yaml 的 rules 列出規則、是否啟用、均線用哪個值（ma_value，Q12）與參數。
規則在 1 分 K 走完時判斷（entry），只看得到 DayView 給的資料；checkpoints 不為 None 時只在這些時刻判斷。
停損、停利只保留介面（exit），M13 不實作任何出場規則（CLAUDE.md）。
"""

from collections.abc import Mapping
from datetime import time
from enum import Enum
from typing import Any, ClassVar

from screener.config import ConfigError, TrendConfig
from screener.realtime.config import RuleSpec
from screener.realtime.daydata import DayData, DayView


class Side(str, Enum):
    LONG = "long"           # 先買後賣
    SHORT = "short"         # 先賣後買

    @property
    def label(self) -> str:
        return "先買後賣" if self is Side.LONG else "先賣後買"


class DaytradeRule:
    id: ClassVar[str]
    side: ClassVar[Side]
    uses_volume: ClassVar[bool] = False     # 用到量：排除只排除量的股日（L27）與前一交易日被排除的股日
    checkpoints: tuple[time, ...] | None = None

    def __init__(self, spec: RuleSpec, trend: TrendConfig) -> None:
        self.spec = spec
        self.ma_value = spec.ma_value
        self.trend_config = trend
        self.configure(spec.params)

    def configure(self, params: Mapping[str, Any]) -> None:
        """檢查並保存參數；參數有錯時 raise ConfigError。"""
        if params:
            raise ConfigError(f"daytrade.yaml > rules > {self.id}：這條規則沒有參數")

    def day_filter(self, day: DayData) -> bool:
        """開盤前與開盤價就能決定的條件（例：跳空）；False 時當天不判斷。"""
        return True

    def entry(self, view: DayView) -> bool:
        raise NotImplementedError

    def exit(self, view: DayView) -> bool:
        """停損、停利的介面：持有部位時每根 1 分 K 走完時呼叫，True 時在下一根的開盤平倉。M13 不實作（CLAUDE.md）。"""
        return False

    @property
    def has_exit(self) -> bool:
        return type(self).exit is not DaytradeRule.exit


_REGISTRY: dict[str, type[DaytradeRule]] = {}


def register(cls: type[DaytradeRule]) -> type[DaytradeRule]:
    if cls.id in _REGISTRY:
        raise ValueError(f"規則 id 重複：{cls.id}")
    _REGISTRY[cls.id] = cls
    return cls


def registered() -> dict[str, type[DaytradeRule]]:
    return dict(_REGISTRY)


def param(params: Mapping[str, Any], key: str, kind: type, rule_id: str) -> Any:
    where = f"daytrade.yaml > rules > {rule_id} > params"
    if key not in params:
        raise ConfigError(f"{where}：缺少 `{key}`")
    value = params[key]
    ok = (isinstance(value, (int, float)) and not isinstance(value, bool)) if kind is float else \
        (isinstance(value, kind) and not (kind is int and isinstance(value, bool)))
    if not ok:
        raise ConfigError(f"{where} > {key}：型別不符，實際為 {value!r}")
    return float(value) if kind is float else value


def time_param(params: Mapping[str, Any], key: str, rule_id: str) -> time:
    text = param(params, key, str, rule_id)
    try:
        return time.fromisoformat(text)
    except ValueError:
        raise ConfigError(f"daytrade.yaml > rules > {rule_id} > params > {key}：時間格式應為 HH:MM") from None
