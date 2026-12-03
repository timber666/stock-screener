"""D52 的兩個研究：python -m screener rt-volume（REALTIME_PLAN.md 7.2 第 7 點，L24）。

早盤量（daytrade.yaml 的 studies.early_volume）：
- 跳空分兩組：開盤 > 昨高、開盤漲幅（相對參考價）≥ gap_pct%；趨勢分兩種：盤整且站上月線（開盤當下的暫定 K 棒）、不限。
- 每個 checkpoint：之前的 1 分 K 累積量 ÷ 前一交易日 1 分 K 的量合計（同口徑），另以 screener.db 日 K 的昨量計算對照（D21）。
- 當天：在 checkpoint 那一根的開盤進場，以回測工具（realtime/simulate.py）算到收盤：成交、出場、成本、滑價、漲跌停同 rt-backtest。
- 之後：當天收盤到之後第 h 個交易日收盤的超額報酬（還原權息，減去觀察清單同期間的等權平均，D32）。
- 2486 一詮的案例：開盤後幾分鐘的 1 分 K、各 checkpoint 的早盤量倍數與進場價（需要先以 rt-backfill --case 回補）。

量能曲線（studies.volume_curve）：累積量 ÷ 全天量的每分鐘分布（依前 N 個交易日的平均成交值分組）、重點時點的比例表、
13:10 的預估全日量的誤差，以及「爆量」判斷和收盤後的一致程度（口徑同 13:10 的 scan，D29、D21）。

排除 rt-check 的排除清單：全部排除的股日，以及只排除量的股日（L26、L27）；早盤量另外排除前一交易日被排除的股日。
兩個資料庫都以唯讀開啟，不登入 Shioaji。輸出到 realtime.yaml 的 volume.output_dir。結果只描述統計，不構成投資建議。
"""

import html
import logging
import sys
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any, TextIO

import numpy as np
import pandas as pd

from screener.analysis.market import limit_prices
from screener.config import AppConfig
from screener.data.db import SqlitePriceStore
from screener.jobs import JobFailed
from screener.jobs.rt_backtest import _exclusions, _stocks
from screener.models import Trend
from screener.realtime.config import DaytradeConfig, RealtimeConfig, RuleSpec
from screener.realtime.daydata import DayData
from screener.realtime.exclusions import Exclusions
from screener.realtime.intraday import IntradayStore
from screener.realtime.rules.base import DaytradeRule, Side
from screener.realtime.rules.early_volume import gap_up, opening_trend
from screener.realtime.simulate import FILLED, period_of, record_row, simulate
from screener.realtime.stockdays import iter_days, load_daily
from screener.realtime.volume_study import (CurveHistogram, bucket_order, cumulative_before, cumulative_through,
                                            forward_excess, minute_grid, ratio_groups, summarize_groups,
                                            turnover_groups)

logger = logging.getLogger(__name__)

PERIODS = ("觀察段", "驗證段")
GAP_LABELS = {"prev_high": "開盤 > 昨高", "pct": "開盤漲幅 ≥ {pct:g}%"}
TREND_LABELS = {"range_above_ma": "盤整且站上月線", "any": "不限趨勢"}


class _StudyEntry(DaytradeRule):
    """早盤量的進場（先買後賣），只用來交給回測工具計算成交與出場。"""

    id = "early_volume_study"
    side = Side.LONG

    def entry(self, view) -> bool:      # 不會被呼叫：研究直接指定進場的位置
        return True


def run(config: AppConfig, realtime: RealtimeConfig, daytrade: DaytradeConfig, *, codes: Sequence[str] | None = None,
        out: TextIO | None = None, now: datetime | None = None) -> Path:
    out = out or sys.stdout
    stocks = _stocks(config, codes)
    exclusions = _exclusions(realtime)
    study = daytrade.studies.early_volume
    curve = daytrade.studies.volume_curve
    settings = daytrade.backtest
    entry_rule = _StudyEntry(RuleSpec(id=_StudyEntry.id, enabled=True, ma_value="completed", params={}),
                             config.rules.trend)
    grid = minute_grid(daytrade.session)
    histogram = CurveHistogram(PERIODS, curve.groups, len(grid))
    try:
        store = IntradayStore(realtime.backfill.db_path, readonly=True)
        daily_store = SqlitePriceStore(config.settings.db_path, readonly=True)
    except FileNotFoundError as exc:
        raise JobFailed(str(exc)) from exc
    early_rows: list[dict[str, Any]] = []
    curve_rows: list[dict[str, Any]] = []
    study_days: set[date] = set()
    with store, daily_store:
        dailies = {stock.code: daily for stock in stocks if (daily := load_daily(daily_store, stock.code))}
        groups = turnover_groups({code: d.bars for code, d in dailies.items()}, curve.turnover_days, curve.groups)
        excess = forward_excess({code: d.adjusted_close for code, d in dailies.items()}, study.horizons)
        for stock in stocks:
            daily = dailies.get(stock.code)
            if daily is None:
                continue
            for day in iter_days(stock, daily, store, daytrade):
                if exclusions.excluded(stock.code, day.day, volume=True):
                    continue
                study_days.add(day.day)
                period = period_of(day.day.isoformat(), settings.validation_start)
                group = groups.at[day.day, stock.code] if day.day in groups.index else np.nan
                if pd.notna(group):
                    today_volume = int(daily.bars.at[day.day, "volume"])      # 收盤後的判斷用（不給規則看）
                    curve_rows.append(_curve_day(day, int(group), period, grid, curve, histogram, today_volume))
                prior_ok = day.prior_day is None or not exclusions.excluded(stock.code, day.prior_day, volume=True)
                if day.prior and prior_ok:
                    early_rows.extend(_early_day(day, period, study, settings, entry_rule, config, excess))
            logger.debug("rt-volume %s 完成", stock.code)
        case = _case(store, daytrade)

    out_dir = realtime.volume.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    trading_days = {p: sum(1 for d in study_days if period_of(d.isoformat(), settings.validation_start) == p)
                    for p in PERIODS}
    early = pd.DataFrame(early_rows)
    tables = _early_tables(early, study, trading_days)
    tables.update(_curve_tables(pd.DataFrame(curve_rows), histogram, grid, curve))
    tables["case"] = case
    early.to_csv(out_dir / "early_volume_trades.csv", index=False, encoding="utf-8")
    for name, table in tables.items():
        table.to_csv(out_dir / f"{name}.csv", index=False, encoding="utf-8")
    (out_dir / "report.html").write_text(_report(tables, trading_days, exclusions, daytrade, now or datetime.now(),
                                                 len(stocks)), encoding="utf-8")
    filled = int((early["status"] == FILLED).sum()) if len(early) else 0
    out.write(f"rt-volume：早盤量 {filled:,} 筆（跳空的股日 × checkpoint），量能曲線 {len(curve_rows):,} 個股日"
              f"（{len(study_days):,} 個交易日）；輸出：{out_dir}\n")
    logger.info("rt-volume 輸出到 %s", out_dir)
    return out_dir


# --- 早盤量 -----------------------------------------------------------------------

def _early_day(day: DayData, period: str, study, settings, entry_rule: DaytradeRule, config: AppConfig,
               excess: dict[int, pd.DataFrame]) -> list[dict[str, Any]]:
    gaps = {"prev_high": gap_up(day.daily, day.open, "prev_high"),
            "pct": gap_up(day.daily, day.open, "pct", study.gap_pct)}
    if not any(gaps.values()):
        return []
    trend, above = opening_trend(day.stock, day.day, day.daily, day.open, config.rules.trend, study.trend_ma)
    prior_volume = day.prior_volume
    after = {h: _value(table, day.day, day.code) for h, table in excess.items()}
    rows = []
    for checkpoint in study.checkpoints:
        moment = datetime.combine(day.day, checkpoint)
        done = [i for i, bar in enumerate(day.bars) if bar.end <= moment]
        if not done or prior_volume <= 0:          # checkpoint 之前還沒有成交：開盤價還不知道
            continue
        index = done[-1]
        cumulative = day.cumulative_volume[index]
        record = simulate(day, index, moment, entry_rule, settings)
        if record is None:
            continue
        row = {"code": day.code, "name": day.stock.name, "date": day.day.isoformat(), "期間": period,
               "checkpoint": f"{checkpoint:%H:%M}", "gap_prev_high": gaps["prev_high"], "gap_pct": gaps["pct"],
               "trend": trend.value, "above_ma": above, "range_above_ma": trend is Trend.RANGE and above,
               "open": day.open, "reference": day.daily.reference, "cumulative": cumulative,
               "prior_volume": prior_volume, "ratio": cumulative / prior_volume,
               "prior_daily_volume": day.daily.prev_volume,
               "ratio_daily": cumulative / day.daily.prev_volume if day.daily.prev_volume else np.nan}
        trade = record_row(record, settings.slippage_ticks)
        row.update({key: trade[key] for key in ("status", "entry_time", "entry_price", "exit_time", "exit_price",
                                                "exit_reason", "cannot_close")})
        row.update({key: value for key, value in trade.items() if key.startswith(("gross_s", "net_s"))})
        row.update({f"excess_{h}d": value for h, value in after.items()})
        rows.append(row)
    return rows


def _value(table: pd.DataFrame, day: date, code: str) -> float:
    try:
        value = table.at[day, code]
    except KeyError:
        return np.nan
    return float(value) if pd.notna(value) else np.nan


def _early_tables(early: pd.DataFrame, study, trading_days: dict[str, int]) -> dict[str, pd.DataFrame]:
    if early.empty:
        return {"early_volume_summary": pd.DataFrame(), "early_volume_daily_ratio": pd.DataFrame()}
    values = ["gross_s0", *(f"net_s{n}" for n in (0, 1, 2) if f"net_s{n}" in early),
              *(f"excess_{h}d" for h in study.horizons)]
    tables = {}
    for name, ratio_column in (("early_volume_summary", "ratio"), ("early_volume_daily_ratio", "ratio_daily")):
        expanded = []
        for gap in ("prev_high", "pct"):
            gap_rows = early[early[f"gap_{gap}"]]
            for trend in ("range_above_ma", "any"):
                trend_rows = gap_rows[gap_rows["range_above_ma"]] if trend == "range_above_ma" else gap_rows
                for row in trend_rows.itertuples(index=False):
                    base = row._asdict()
                    labels = ["全部", *ratio_groups(base[ratio_column], study.ratios)] \
                        if pd.notna(base[ratio_column]) else ["全部"]
                    for label in labels:
                        expanded.append({**base, "跳空": GAP_LABELS[gap].format(pct=study.gap_pct),
                                         "趨勢": TREND_LABELS[trend], "早盤量": label})
        frame = pd.DataFrame(expanded)
        order = {label: i for i, label in enumerate(bucket_order(study.ratios))}
        frame = frame.assign(_order=frame["早盤量"].map(order)).sort_values(
            ["跳空", "趨勢", "checkpoint", "_order", "期間"], kind="stable")
        tables[name] = summarize_groups(frame, ["跳空", "趨勢", "checkpoint", "早盤量", "期間"], values, trading_days)
    return tables


def _case(store: IntradayStore, daytrade: DaytradeConfig) -> pd.DataFrame:
    """2486 一詮的案例：不在觀察清單、沒有 screener.db 的日 K；昨收、昨量取前一個有 1 分 K 的交易日。"""
    study = daytrade.studies.early_volume
    bars = store.bars(study.case_code, None, study.case_date)
    today = [bar for bar in bars if bar.start.date() == study.case_date]
    previous_days = sorted({bar.start.date() for bar in bars if bar.start.date() < study.case_date})
    if not today or not previous_days:
        return pd.DataFrame([{"說明": f"intraday.db 沒有 {study.case_code} {study.case_date} 與前一交易日的 1 分 K："
                                    "先執行 rt-backfill --case"}])
    prior = [bar for bar in bars if bar.start.date() == previous_days[-1]]
    prev_close = prior[-1].close
    prev_volume = sum(bar.volume for bar in prior)
    up, _ = limit_prices(prev_close)
    rows = []
    cumulative = 0
    for bar in today[:study.case_minutes]:
        cumulative += bar.volume
        rows.append({"時間": f"{bar.start:%H:%M}", "開": bar.open, "高": bar.high, "低": bar.low, "收": bar.close,
                     "量": bar.volume, "累積量": cumulative, "累積量 ÷ 昨量": round(cumulative / prev_volume, 3),
                     "漲停": bar.high >= up})
    frame = pd.DataFrame(rows)
    frame.attrs.update(prev_day=previous_days[-1].isoformat(), prev_close=prev_close, prev_volume=prev_volume,
                       limit_up=up)
    return frame


# --- 量能曲線 ---------------------------------------------------------------------

def _curve_day(day: DayData, group: int, period: str, grid, curve, histogram: CurveHistogram,
               today_daily: int) -> dict[str, Any]:
    total = day.cumulative_volume[-1]
    through = cumulative_through(day.bars, grid)
    histogram.add(period, group, through / total)
    before = cumulative_before(day.bars, [*curve.key_times, curve.estimate_at])
    row = {"code": day.code, "date": day.day.isoformat(), "期間": period, "組別": group, "全天量": total,
           "estimate_cumulative": int(before[-1]), "prior_daily_volume": day.daily.prev_volume,
           "today_daily_volume": today_daily}
    for t, value in zip(curve.key_times, before):
        row[f"{t:%H:%M}"] = value / total
    return row


def _curve_tables(rows: pd.DataFrame, histogram: CurveHistogram, grid, curve) -> dict[str, pd.DataFrame]:
    if rows.empty:
        return {"volume_curve": pd.DataFrame(), "volume_key_times": pd.DataFrame(),
                "volume_estimate": pd.DataFrame(), "volume_spike": pd.DataFrame()}
    quantiles = histogram.quantiles([0.25, 0.5, 0.75])
    curve_rows = []
    for p, period in enumerate(histogram.periods):
        for g in range(quantiles.shape[1]):
            for m, minute in enumerate(grid):
                q25, q50, q75 = quantiles[p, g, m]
                curve_rows.append({"期間": period, "組別": g + 1, "分鐘": f"{minute:%H:%M}", "25%": q25, "中位數": q50,
                                   "75%": q75})
    keys = [f"{t:%H:%M}" for t in curve.key_times]
    key_rows = []
    for (period, group), part in rows.groupby(["期間", "組別"], sort=True):
        row = {"期間": period, "組別": int(group) + 1, "股日": len(part)}
        for key in keys:
            row[f"{key} 中位數%"] = round(part[key].median() * 100, 1)
            row[f"{key} 25～75%"] = f"{part[key].quantile(0.25) * 100:.1f}～{part[key].quantile(0.75) * 100:.1f}"
        key_rows.append(row)
    estimate, spike = _estimate(rows, curve)
    return {"volume_curve": pd.DataFrame(curve_rows), "volume_key_times": pd.DataFrame(key_rows),
            "volume_estimate": estimate, "volume_spike": spike}


def _estimate(rows: pd.DataFrame, curve) -> tuple[pd.DataFrame, pd.DataFrame]:
    """13:10 的預估全日量：比例的中位數以觀察段算出（依組別），兩段都列出誤差與爆量判斷的一致程度。"""
    key = f"{curve.estimate_at:%H:%M}"
    ratio = rows["estimate_cumulative"] / rows["全天量"]
    medians = ratio[rows["期間"] == PERIODS[0]].groupby(rows["組別"]).median()
    estimated = rows["estimate_cumulative"] / rows["組別"].map(medians)
    error = estimated / rows["全天量"] - 1
    frame = rows.assign(estimated=estimated, error=error)
    estimate_rows = []
    for (period, group), part in frame.groupby(["期間", "組別"], sort=True):
        err = part["error"].dropna()
        estimate_rows.append({"期間": period, "組別": int(group) + 1, "股日": len(part),
                              f"{key} 比例的中位數%（觀察段）": round(medians.get(group, np.nan) * 100, 1),
                              "誤差中位數%": round(err.median() * 100, 1),
                              "絕對誤差中位數%": round(err.abs().median() * 100, 1),
                              "絕對誤差 90%": round(err.abs().quantile(0.9) * 100, 1)})
    spike_rows = []
    valid = frame.dropna(subset=["today_daily_volume", "prior_daily_volume", "estimated"])
    valid = valid[valid["prior_daily_volume"] > 0]
    threshold = valid["prior_daily_volume"] * curve.volume_ratio
    final = valid["today_daily_volume"] >= threshold
    judged = {f"直接用 {key} 的累積量": valid["estimate_cumulative"] >= threshold,
              "用預估全日量": valid["estimated"] >= threshold}
    for period in PERIODS:
        mask = valid["期間"] == period
        for name, judgment in judged.items():
            j, f = judgment[mask], final[mask]
            spike_rows.append({"期間": period, "判斷": name, "股日": int(mask.sum()),
                               "和收盤後相同%": round((j == f).mean() * 100, 1) if mask.any() else None,
                               "收盤後爆量": int(f.sum()), "抓到%": round((j & f).sum() / f.sum() * 100, 1) if f.sum() else None,
                               "判斷爆量": int(j.sum()),
                               "其中收盤後也爆量%": round((j & f).sum() / j.sum() * 100, 1) if j.sum() else None})
    return pd.DataFrame(estimate_rows), pd.DataFrame(spike_rows)


# --- 報告 ---------------------------------------------------------------------------

def _report(tables: dict[str, pd.DataFrame], trading_days: dict[str, int], exclusions: Exclusions,
            daytrade: DaytradeConfig, now: datetime, stock_count: int) -> str:
    study = daytrade.studies.early_volume
    curve = daytrade.studies.volume_curve
    parts = [f"<h1>D52 的兩個研究：早盤量與量能曲線</h1>",
             f"<p>產生時間 {now:%Y-%m-%d %H:%M}｜{stock_count} 檔｜觀察段 {trading_days.get(PERIODS[0], 0):,} 個交易日、"
             f"驗證段 {trading_days.get(PERIODS[1], 0):,} 個交易日（{daytrade.backtest.validation_start} 起）｜排除："
             f"全部 {exclusions.count('all'):,} 個股日、只排除量 {exclusions.count('volume'):,} 個股日（L26、L27）。</p>",
             "<h2>早盤量</h2>",
             f"<p>跳空的股日在 checkpoint（{'、'.join(f'{t:%H:%M}' for t in study.checkpoints)}）以之前的累積量 ÷ "
             "前一交易日 1 分 K 的量合計分組（巢狀：≥ 1 包含 ≥ 2、≥ 3），在那一根的開盤進場、算到收盤（成本與滑價同 rt-backtest）；"
             f"之後是當天收盤到第 {'、'.join(str(h) for h in study.horizons)} 個交易日收盤的超額報酬（還原權息，減去觀察清單"
             "同期間的等權平均）。報酬以 % 表示，勝率以扣成本後、沒有滑價大於 0 計算。</p>",
             _table(tables["early_volume_summary"]),
             "<h3>對照：以 screener.db 日 K 的昨量計算（含零股、盤後定價、鉅額交易，D21）</h3>",
             _table(tables["early_volume_daily_ratio"]),
             f"<h3>案例：{study.case_code} {study.case_date}</h3>", _case_html(tables["case"]),
             "<h2>量能曲線</h2>",
             f"<p>累積量 ÷ 全天量（1 分 K 的合計，含 13:30）。依前 {curve.turnover_days} 個交易日的平均成交值每天分 "
             f"{curve.groups} 組（1 = 最小）。重點時點的累積量算到那個時間之前。完整的每分鐘分布在 volume_curve.csv。</p>",
             _table(tables["volume_key_times"]),
             f"<h3>{curve.estimate_at:%H:%M} 的預估全日量</h3>",
             f"<p>預估 = {curve.estimate_at:%H:%M} 的累積量 ÷ 該組比例的中位數（觀察段）；誤差 = 預估 ÷ 實際 − 1。</p>",
             _table(tables["volume_estimate"]),
             "<h3>爆量判斷和收盤後的一致程度</h3>",
             f"<p>口徑同 13:10 的 scan：今日量 ≥ 昨量 × {curve.volume_ratio:g}，昨量用 screener.db 的日 K（D29、D21）；"
             "收盤後的判斷用 screener.db 當天的日 K。抓到 = 收盤後爆量的股日中判斷為爆量的比例。</p>",
             _table(tables["volume_spike"]),
             "<h2>已知的限制</h2><ul><li>只用目前的觀察清單，有存活者偏差（D32）。</li>"
             "<li>以 1 分 K 的開盤價成交，沒有考慮委託量對價格的影響；處置股的狀態沒有歷史資料。</li>"
             "<li>結果只描述統計，不構成投資建議。</li></ul>"]
    style = ("<style>body{font-family:sans-serif;margin:16px;max-width:1200px}table{border-collapse:collapse;"
             "font-size:12px}th,td{padding:3px 6px;border-bottom:1px solid #ddd;text-align:right}"
             "th{background:#f4f4f4}</style>")
    return (f"<!doctype html><html lang=\"zh-Hant\"><meta charset=\"utf-8\"><title>rt-volume</title>{style}<body>"
            f"{''.join(parts)}</body></html>\n")


def _table(frame: pd.DataFrame) -> str:
    return frame.to_html(index=False, na_rep="-", border=0) if not frame.empty else "<p>沒有資料。</p>"


def _case_html(frame: pd.DataFrame) -> str:
    if "說明" in frame:
        return f"<p>{html.escape(str(frame['說明'].iloc[0]))}</p>"
    attrs = frame.attrs
    return (f"<p>前一交易日 {attrs.get('prev_day')}：收盤 {attrs.get('prev_close')}、1 分 K 的量合計 "
            f"{attrs.get('prev_volume'):,} 張；漲停價 {attrs.get('limit_up')}。</p>" + _table(frame))
