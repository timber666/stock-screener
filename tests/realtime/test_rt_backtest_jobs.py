"""rt-backtest、rt-volume 的指令（REALTIME_PLAN.md 7.2 第 6、7 點）。

手工構造（1303，日 K 30 個平日到 11-20，價格 100、量 1,000 張；11-20 開 105 高 110 低 104 收 108、量 1,500 張）：
- 11-19 的 1 分 K：09:00 量 60、13:30 量 40（合計 100）。
- 11-20 的 1 分 K：09:00 105 量 100、09:09 106 量 50、09:10 107 量 10、13:30 108 量 10。開盤 105 > 昨高 100（跳空）。
  - 09:05：之前累積 100 → 1.0 倍，進場在 09:09 那根的開盤 106；09:10：之前累積 150 → 1.5 倍，進場 107。
  - 09:15、09:30：下一根是 13:30（晚於 13:24），不進場。
  - 平倉 13:30 的 108；扣成本前 108 ÷ 106 − 1、108 ÷ 107 − 1。
- 量能曲線：13:10 之前的累積量 11-19 為 60（÷ 100 = 0.6）、11-20 為 160（÷ 170）。
"""

import io
from dataclasses import replace
from datetime import date, datetime, time
from pathlib import Path

import pandas as pd
import pytest

from screener.config import load_config
from screener.data.db import SqlitePriceStore
from screener.jobs import JobFailed, rt_backtest, rt_volume
from screener.models import DailyBar, Listing, Market
from screener.realtime.bars import Bar
from screener.realtime.config import RuleSpec, load_daytrade_config, load_realtime_config
from screener.realtime.exclusions import Exclusion, write_exclusions
from screener.realtime.intraday import FetchRecord, IntradayStore

CODE, OTHER = "1303", "4977"
DAYS = list(pd.bdate_range(end=date(2026, 11, 20), periods=30).date)
TODAY, PREV = DAYS[-1], DAYS[-2]
RULE = RuleSpec(id="early_volume", enabled=True, ma_value="completed",
                params={"gap": "prev_high", "checkpoint": "09:10", "min_ratio": 1.0, "trend": "any"})


def _bar(day: date, hhmm: str, price: float, volume: int) -> Bar:
    return Bar(datetime.combine(day, time.fromisoformat(hhmm)), 1, price, price, price, price, volume,
               price * volume * 1000)


@pytest.fixture
def world(config_dir: Path):
    config = load_config(config_dir)
    realtime = load_realtime_config(config_dir / "realtime.yaml")
    daytrade = load_daytrade_config(config_dir / "daytrade.yaml")
    daily = [DailyBar(CODE, day, 100.0, 100.0, 100.0, 100.0, 1000) for day in DAYS[:-1]]
    daily.append(DailyBar(CODE, TODAY, 105.0, 110.0, 104.0, 108.0, 1500))
    daily += [DailyBar(OTHER, day, 50.0, 50.0, 50.0, 50.0, 9000) for day in DAYS]
    with SqlitePriceStore(config.settings.db_path) as store:
        store.upsert_bars(daily)
        store.upsert_listings([Listing(CODE, Market.TSE, date(2000, 1, 1)), Listing(OTHER, Market.OTC, date(2000, 1, 1))])
    bars = [_bar(PREV, "09:00", 100, 60), _bar(PREV, "13:30", 100, 40),
            _bar(TODAY, "09:00", 105, 100), _bar(TODAY, "09:09", 106, 50), _bar(TODAY, "09:10", 107, 10),
            _bar(TODAY, "13:30", 108, 10)]
    with IntradayStore(realtime.backfill.db_path) as store:
        store.save_query(FetchRecord(CODE, PREV, TODAY, datetime(2026, 11, 20, 14, 30), 2, len(bars), 0, 0, "ok"),
                         bars, {PREV: 2, TODAY: 4})
    write_exclusions(realtime.check.output_dir / "excluded.csv", [])
    return config, realtime, replace(daytrade, rules=(RULE,))


def test_rt_backtest_writes_trades_and_statistics(world) -> None:
    config, realtime, daytrade = world
    out = io.StringIO()

    (path,) = rt_backtest.run(config, realtime, daytrade, out=out, now=datetime(2026, 11, 21, 9, 0))

    trades = pd.read_csv(path / "trades.csv", dtype={"code": str})
    assert trades[["code", "date", "signal_time", "entry_time", "entry_price", "exit_price"]].values.tolist() == [
        [CODE, "2026-11-20", "09:10", "09:10", 107.0, 108.0]]
    assert trades["gross_s0"].iloc[0] == pytest.approx(108 / 107 - 1)
    summary = pd.read_csv(path / "summary.csv")
    assert summary[["期間", "筆數", "每天平均筆數"]].values.tolist() == [["驗證段", 1, 0.5]]   # 2 個交易日
    assert (path / "by_year.csv").is_file() and (path / "by_entry_period.csv").is_file()
    few = pd.read_csv(path / "few_bars.csv", dtype={"code": str})        # 11-20 只有 4 根 1 分 K（< 30）
    assert few[["code", "date", "day_bars"]].values.tolist() == [[CODE, "2026-11-20", 4]]
    report = (path / "report.html").read_text(encoding="utf-8")
    assert "early_volume" in report and "不構成投資建議" in report
    assert "rt-backtest early_volume：1 筆交易（2 個交易日）" in out.getvalue()


@pytest.mark.parametrize("excluded, trades", [
    (Exclusion(CODE, TODAY, "all", "開高低收不一致"), 0),
    (Exclusion(CODE, PREV, "volume", "13:30 那根的量約 3 倍"), 0),     # 用到量的規則：前一交易日的量有問題也不用
    (Exclusion(CODE, PREV, "all", "開高低收不一致"), 0),
])
def test_rt_backtest_skips_excluded_days(world, excluded: Exclusion, trades: int) -> None:
    config, realtime, daytrade = world
    write_exclusions(realtime.check.output_dir / "excluded.csv", [excluded])

    rt_backtest.run(config, realtime, daytrade, out=io.StringIO())

    path = realtime.backtest.output_dir / "early_volume" / "trades.csv"
    assert path.read_text(encoding="utf-8").strip() == "" or len(pd.read_csv(path)) == trades


def test_rt_backtest_needs_rules_and_exclusions(world) -> None:
    config, realtime, daytrade = world
    with pytest.raises(JobFailed, match="沒有啟用的規則"):
        rt_backtest.run(config, realtime, replace(daytrade, rules=(replace(RULE, enabled=False),)), out=io.StringIO())
    with pytest.raises(JobFailed, match="沒有這些規則"):
        rt_backtest.run(config, realtime, daytrade, rules=["nope"], out=io.StringIO())
    (realtime.check.output_dir / "excluded.csv").unlink()
    with pytest.raises(JobFailed, match="先執行 rt-check"):
        rt_backtest.run(config, realtime, daytrade, out=io.StringIO())


def test_rt_volume_early_volume_and_volume_curve(world) -> None:
    config, realtime, daytrade = world
    # 全部當作觀察段，13:10 的比例中位數才算得出來
    daytrade = replace(daytrade, backtest=replace(daytrade.backtest, validation_start=date(2027, 1, 1)))
    out = io.StringIO()

    out_dir = rt_volume.run(config, realtime, daytrade, out=out, now=datetime(2026, 11, 21, 9, 0))

    early = pd.read_csv(out_dir / "early_volume_trades.csv", dtype={"code": str})
    assert early[["checkpoint", "ratio", "entry_time", "entry_price"]].values.tolist() == [
        ["09:05", 1.0, "09:09", 106.0], ["09:10", 1.5, "09:10", 107.0]]
    assert early["gross_s0"].tolist() == pytest.approx([108 / 106 - 1, 108 / 107 - 1])
    assert early["ratio_daily"].tolist() == pytest.approx([0.1, 0.15])          # 日 K 的昨量 1,000 張（D21）
    # 價格都是 100 的日 K 每天都觸碰 MA5，頭、底一樣高 → 盤整；開盤 105 > MA20（100.25）→ 站上月線
    assert early["trend"].tolist() == ["range", "range"] and early["range_above_ma"].all()
    summary = pd.read_csv(out_dir / "early_volume_summary.csv")
    for trend in ("不限趨勢", "盤整且站上月線"):
        part = summary[(summary["趨勢"] == trend) & (summary["跳空"] == "開盤 > 昨高")]
        assert part.set_index(["checkpoint", "早盤量"])["檔數"].to_dict() == {
            ("09:05", "全部"): 1, ("09:05", "≥ 1"): 1, ("09:10", "全部"): 1, ("09:10", "≥ 1"): 1}
    assert summary[summary["跳空"].str.startswith("開盤漲幅")]["檔數"].tolist() == [1] * 8   # 105 ÷ 100 − 1 = 5% ≥ 3%

    key_times = pd.read_csv(out_dir / "volume_key_times.csv")
    assert key_times["股日"].sum() == 2
    estimate = pd.read_csv(out_dir / "volume_estimate.csv")
    median = (0.6 + 160 / 170) / 2
    assert estimate["13:10 比例的中位數%（觀察段）"].iloc[0] == pytest.approx(round(median * 100, 1))
    spike = pd.read_csv(out_dir / "volume_spike.csv")
    direct = spike[(spike["期間"] == "觀察段") & spike["判斷"].str.startswith("直接")].iloc[0]
    assert (direct["股日"], direct["收盤後爆量"], direct["判斷爆量"]) == (2, 1, 0)     # 11-20 收盤後 1,500 ≥ 1,300
    assert "先執行 rt-backfill --case" in (out_dir / "report.html").read_text(encoding="utf-8")
    assert "rt-volume：早盤量 2 筆" in out.getvalue()
