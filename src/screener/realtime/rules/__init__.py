"""當沖規則（REALTIME_PLAN.md 7.2 第 6 點）。匯入各規則的模組以註冊；使用者的規則在 Q2 之後加入（L23）。"""

from collections.abc import Sequence

from screener.config import ConfigError, TrendConfig
from screener.realtime.config import RuleSpec
from screener.realtime.rules import early_volume  # noqa: F401  匯入以註冊
from screener.realtime.rules.base import DaytradeRule, Side, register, registered

__all__ = ["DaytradeRule", "Side", "build_rules", "register", "registered"]


def build_rules(specs: Sequence[RuleSpec], trend: TrendConfig, ids: Sequence[str] | None = None) -> list[DaytradeRule]:
    """ids 為 None 時取 enabled 的規則；指定 ids 時不論是否啟用，依 ids 的順序。"""
    by_id = {spec.id: spec for spec in specs}
    if ids is None:
        chosen = [spec for spec in specs if spec.enabled]
    else:
        missing = [rule_id for rule_id in ids if rule_id not in by_id]
        if missing:
            raise ConfigError(f"daytrade.yaml 的 rules 沒有這些規則：{', '.join(missing)}")
        chosen = [by_id[rule_id] for rule_id in ids]
    known = registered()
    unknown = [spec.id for spec in chosen if spec.id not in known]
    if unknown:
        raise ConfigError(f"daytrade.yaml > rules：沒有註冊的規則 id：{', '.join(unknown)}（realtime/rules）")
    return [known[spec.id](spec, trend) for spec in chosen]
