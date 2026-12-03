"""當沖回測：python -m screener rt-backtest（REALTIME_PLAN.md 7.2 第 6 點，L21、L22、L24）。

daytrade.yaml 的 rules 中 enabled 的規則（或 --rules 指定的規則），在 intraday.db 的每個股日回測；
排除 rt-check 的排除清單（L26；用到量的規則另外排除 L27 的股日，以及前一交易日被排除的股日）。
兩個資料庫都以唯讀開啟，不登入 Shioaji。輸出到 realtime.yaml 的 backtest.output_dir/<規則>/：

- trades.csv：每筆交易（含漲跌停買不到的訊號）。
- summary.csv、by_year.csv、by_entry_period.csv：觀察段與驗證段分開的統計（D32）。
- report.html：上面三份統計、規則與參數、已知的限制。

結果只描述統計，不構成投資建議。
"""

import html
import logging
import sys
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path
from typing import TextIO

import pandas as pd

from screener.config import AppConfig, ConfigError
from screener.data.db import SqlitePriceStore
from screener.jobs import JobFailed
from screener.realtime.config import BacktestSettings, DaytradeConfig, RealtimeConfig
from screener.realtime.exclusions import FILE_NAME as EXCLUSIONS_FILE
from screener.realtime.exclusions import Exclusions, load_exclusions
from screener.realtime.intraday import IntradayStore
from screener.realtime.rules import DaytradeRule, build_rules
from screener.realtime.simulate import (TradeRecord, entry_period, period_of, run_rule_day, summarize,
                                        trades_frame)
from screener.realtime.stockdays import iter_days, load_daily

logger = logging.getLogger(__name__)

LIMITATIONS = (
    "只用目前的觀察清單，有存活者偏差（同 D32）。",
    "Shioaji 沒有歷史上的處置股與能否現股當沖的狀態，全部視為可以當沖；處置股的分盤交易在 1 分 K 上是零星的幾根。",
    "以 1 分 K 的開盤價成交，沒有考慮委託量對價格的影響。",
    "排除 rt-check 找到的資料問題（L26、L27）：Shioaji 少了成交的股日與日子。",
    "結果只描述統計，不構成投資建議。",
)


def run(config: AppConfig, realtime: RealtimeConfig, daytrade: DaytradeConfig, *,
        rules: Sequence[str] | None = None, codes: Sequence[str] | None = None, start: date | None = None,
        end: date | None = None, out: TextIO | None = None, now: datetime | None = None) -> list[Path]:
    """回傳每條規則的輸出目錄。"""
    out = out or sys.stdout
    try:
        selected = build_rules(daytrade.rules, config.rules.trend, rules)
    except ConfigError as exc:
        raise JobFailed(str(exc)) from exc
    if not selected:
        raise JobFailed("沒有啟用的規則：在 daytrade.yaml 的 rules 設 enabled: true，或用 --rules 指定")
    stocks = _stocks(config, codes)
    exclusions = _exclusions(realtime)
    records: dict[str, list[TradeRecord]] = {rule.id: [] for rule in selected}
    trading_days: set[date] = set()
    skipped = {rule.id: 0 for rule in selected}
    try:
        store = IntradayStore(realtime.backfill.db_path, readonly=True)
        daily_store = SqlitePriceStore(config.settings.db_path, readonly=True)
    except FileNotFoundError as exc:
        raise JobFailed(str(exc)) from exc
    with store, daily_store:
        for stock in stocks:
            daily = load_daily(daily_store, stock.code)
            if daily is None:
                continue
            for day in iter_days(stock, daily, store, daytrade, start, end):
                trading_days.add(day.day)
                for rule in selected:
                    if _skip(rule, exclusions, stock.code, day.day, day.prior_day):
                        skipped[rule.id] += 1
                        continue
                    records[rule.id].extend(run_rule_day(rule, day, daytrade.backtest))
            logger.debug("rt-backtest %s 完成", stock.code)

    paths = []
    for rule in selected:
        path = _write(rule, records[rule.id], trading_days, skipped[rule.id], exclusions, realtime, daytrade,
                      now or datetime.now(), start, end, len(stocks))
        paths.append(path)
        filled = sum(1 for r in records[rule.id] if r.status == "filled")
        out.write(f"rt-backtest {rule.id}：{filled:,} 筆交易（{len(trading_days):,} 個交易日）；輸出：{path}\n")
    return paths


def _stocks(config: AppConfig, codes: Sequence[str] | None):
    stocks = list(config.watchlist.stocks)
    if codes:
        known = {stock.code for stock in stocks}
        unknown = [code for code in codes if code not in known]
        if unknown:
            raise JobFailed(f"不在觀察清單的代號：{', '.join(unknown)}")
        stocks = [stock for stock in stocks if stock.code in set(codes)]
    return stocks


def _exclusions(realtime: RealtimeConfig) -> Exclusions:
    try:
        return load_exclusions(realtime.check.output_dir / EXCLUSIONS_FILE)
    except FileNotFoundError as exc:
        raise JobFailed(str(exc)) from exc


def _skip(rule: DaytradeRule, exclusions: Exclusions, code: str, day: date, prev_day: date | None) -> bool:
    if exclusions.excluded(code, day):
        return True
    if rule.uses_volume:            # 早盤量等用到量的規則：當天或前一交易日的量有問題都不用（L26、L27）
        return exclusions.excluded(code, day, volume=True) or (
            prev_day is not None and exclusions.excluded(code, prev_day, volume=True))
    return False


def _write(rule: DaytradeRule, records: Sequence[TradeRecord], trading_days: set[date], skipped: int,
           exclusions: Exclusions, realtime: RealtimeConfig, daytrade: DaytradeConfig, now: datetime,
           start: date | None, end: date | None, stock_count: int) -> Path:
    settings = daytrade.backtest
    out_dir = realtime.backtest.output_dir / rule.id
    out_dir.mkdir(parents=True, exist_ok=True)
    trades = trades_frame(records, settings.slippage_ticks)
    trades.to_csv(out_dir / "trades.csv", index=False, encoding="utf-8")
    days_by_period = _days_by_period(trading_days, settings)
    tables = _tables(trades, settings, days_by_period)
    for name, table in tables.items():
        table.to_csv(out_dir / f"{name}.csv", index=False, encoding="utf-8")
    (out_dir / "report.html").write_text(
        _report(rule, tables, trading_days, skipped, exclusions, settings, now, start, end, stock_count),
        encoding="utf-8")
    return out_dir


def _days_by_period(trading_days: set[date], settings: BacktestSettings) -> dict[str, int]:
    counts: dict[str, int] = {}
    for day in trading_days:
        key = period_of(day.isoformat(), settings.validation_start)
        counts[key] = counts.get(key, 0) + 1
    return counts


def _tables(trades: pd.DataFrame, settings: BacktestSettings, days_by_period: dict[str, int]) -> dict[str, pd.DataFrame]:
    if trades.empty:
        empty = pd.DataFrame()
        return {"summary": empty, "by_year": empty, "by_entry_period": empty, "few_bars": empty}
    trades = trades.assign(期間=[period_of(day, settings.validation_start) for day in trades["date"]],
                           年度=trades["date"].str[:4],
                           進場時段=[entry_period(t, settings.entry_periods) for t in trades["entry_time"]])
    ticks = settings.slippage_ticks
    few = trades[(trades["status"] == "filled") & (trades["day_bars"] < settings.few_bars)]
    return {"summary": summarize(trades, ["期間"], ticks, days_by_period),
            "by_year": summarize(trades, ["年度"], ticks),
            "by_entry_period": summarize(trades, ["期間", "進場時段"], ticks),
            "few_bars": few[["code", "name", "date", "day_bars", "entry_time", "entry_price", "exit_time",
                             "exit_price", "net_s0"]].reset_index(drop=True)}


def _report(rule: DaytradeRule, tables: dict[str, pd.DataFrame], trading_days: set[date], skipped: int,
            exclusions: Exclusions, settings: BacktestSettings, now: datetime, start: date | None, end: date | None,
            stock_count: int) -> str:
    first = min(trading_days).isoformat() if trading_days else "-"
    last = max(trading_days).isoformat() if trading_days else "-"
    params = ", ".join(f"{key}={value}" for key, value in rule.spec.params.items()) or "（無）"
    parts = [f"<h1>當沖回測：{html.escape(rule.id)}</h1>",
             f"<p>產生時間 {now:%Y-%m-%d %H:%M}｜範圍 {first}～{last}（{len(trading_days):,} 個交易日、{stock_count} 檔）"
             f"｜方向 {rule.side.label}｜均線 {rule.ma_value}｜參數 {html.escape(params)}</p>",
             f"<p>成交：訊號成立的下一根 1 分 K 開盤價；最晚在 {settings.last_entry:%H:%M} 那根進場；"
             f"{settings.exit_time:%H:%M} 強制平倉（L21）。成本：手續費 {settings.commission_pct}% × "
             f"{settings.commission_discount}、每筆最低 {settings.min_commission:g} 元，證交稅 {settings.tax_pct}%；"
             f"每筆 {settings.trade_amount:,.0f} 元（L22）。驗證段從 {settings.validation_start} 起（D32）。報酬以 % 表示，"
             "勝率以扣成本後大於 0 計算。</p>",
             f"<p>排除（rt-check 的 {EXCLUSIONS_FILE}，L26、L27）：全部排除 {exclusions.count('all'):,} 個股日、"
             f"只排除量 {exclusions.count('volume'):,} 個股日；這條規則略過 {skipped:,} 個股日。</p>"]
    titles = {"summary": "觀察段與驗證段", "by_year": "依年度", "by_entry_period": "依進場時段",
              "few_bars": f"當天 1 分 K 少於 {settings.few_bars} 根的交易（處置股的分盤交易等）"}
    for name, title in titles.items():
        table = tables[name]
        parts.append(f"<h2>{title}</h2>")
        parts.append(table.to_html(index=False, na_rep="-", border=0) if not table.empty else "<p>沒有交易。</p>")
    parts.append("<h2>已知的限制</h2><ul>" + "".join(f"<li>{html.escape(text)}</li>" for text in LIMITATIONS) + "</ul>")
    style = ("<style>body{font-family:sans-serif;margin:16px;max-width:1100px}table{border-collapse:collapse;"
             "font-size:13px}th,td{padding:3px 8px;border-bottom:1px solid #ddd;text-align:right}"
             "th{background:#f4f4f4}</style>")
    return f"<!doctype html><html lang=\"zh-Hant\"><meta charset=\"utf-8\"><title>rt-backtest {html.escape(rule.id)}" \
           f"</title>{style}<body>{''.join(parts)}</body></html>\n"
