"""CLI 入口：python -m screener <command>（PROJECT_PLAN.md 第 12 節）。

研究指令（events、backtest、trade-backtest、signal-report、market-update、market-check、factor-report、portfolio-backtest、
portfolio-track、factor-snapshot）的程式在執行該指令時才匯入：每日排程的 update、scan
不載入任何研究程式、研究設定與研究套件（PROJECT_PLAN.md 10.4）。

盤中即時系統的指令（rt-probe、rt-record、rt-bars、rt-backfill、rt-check）同樣在執行時才匯入：update、scan 不載入 shioaji 與 screener.realtime
（REALTIME_PLAN.md 4.2）。
"""

import argparse
import logging
import sys
from collections.abc import Sequence
from datetime import date, datetime, time
from pathlib import Path

from screener.config import (AppConfig, ConfigError, DiscordSettings, ResearchConfig, Secrets, load_backtest_config,
                             load_config, load_research_config, load_rules, load_secrets, load_settings)
from screener.jobs import JobFailed, analyze, daily_update, intraday_scan
from screener.logging_setup import setup_logging
from screener.notify.base import Notifier, NotifyError
from screener.notify.discord import MESSAGE_LIMIT, DiscordWebhook
from screener.notify.message import format_failure

logger = logging.getLogger("screener.cli")     # 以 -m 執行時 __name__ 是 "__main__"

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_CONFIG_ERROR = 2

ENV_FILE = Path(".env")                         # 與 config/ 一樣相對於目前目錄


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="screener",
        description="台股技術面盤中選股系統：盤後更新日 K，盤中依技術面規則篩選觀察清單並推播 Discord。",
    )
    parser.add_argument(
        "--config-dir",
        type=Path,
        default=Path("config"),
        help="設定檔目錄（預設：%(default)s）",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="輸出 DEBUG 等級的 log")
    commands = parser.add_subparsers(dest="command", required=True, metavar="<command>")

    update = commands.add_parser(
        "update",
        help="盤後更新資料庫",
        description="向 FinMind 補抓觀察清單的日 K 並寫入資料庫。",
    )
    update.add_argument(
        "--since",
        type=_parse_date,
        metavar="YYYY-MM-DD",
        help="把日 K 往前回補到這一天（供回測使用）；不指定時只補抓資料庫最後一筆之後的資料",
    )

    commands.add_parser(
        "events",
        help="抓取除權息、減資與面額變更（回測使用）",
        description="向 FinMind 抓取觀察清單的除權息、減資與面額變更並寫入資料庫，期間涵蓋資料庫中的日 K；"
                    "完成後以官方除權息參考價交叉驗證。",
    )

    scan = commands.add_parser(
        "scan",
        help="盤中掃描並推播",
        description="以盤中暫定 K 棒執行規則引擎，依族群分組推播到 Discord。",
    )
    scan.add_argument("--dry-run", action="store_true", help="只印在終端，不推播")
    scan.add_argument(
        "--replay",
        type=_parse_date,
        metavar="YYYY-MM-DD",
        help="以該日日 K 當作「今日」重跑，供非交易時段測試與展示；可與 --dry-run 併用",
    )

    backtest_parser = commands.add_parser(
        "backtest",
        help="訊號回測",
        description="以資料庫的歷史日 K 逐日回放規則，統計訊號後的報酬並與同日觀察清單的平均比較，"
                    "輸出終端摘要、CSV 與圖表報表（設定在 config/backtest.yaml）。需先執行 update --since 與 events。",
    )
    backtest_parser.add_argument("--start", type=_parse_date, metavar="YYYY-MM-DD",
                                 help="訊號的起始日（預設為 backtest.yaml 的 signal_start）")
    backtest_parser.add_argument("--end", type=_parse_date, metavar="YYYY-MM-DD",
                                 help="訊號的結束日（預設為資料庫最後一天）")
    backtest_parser.add_argument("--horizon", type=int, metavar="N",
                                 help="終端摘要與單一天數圖表使用的持有天數（預設為 backtest.yaml 的 summary_horizon）")
    backtest_parser.add_argument("--rules-file", type=Path, metavar="PATH",
                                 help="改用另一份規則檔回測，不影響每日推播（預設為 config/rules.yaml）")
    backtest_parser.add_argument("--rules", type=_parse_ids, metavar="ID,ID",
                                 help="只回測指定的觸發規則 id，以逗號分隔")
    _add_universe(backtest_parser)

    trade_parser = commands.add_parser(
        "trade-backtest",
        help="交易回測：照進出場規則模擬一個帳戶",
        description="照 rules.yaml 的進場與出場規則模擬一個帳戶，比較檔數上限與挑選方式（設定在 config/backtest.yaml "
                    "的 trade）。預設只跑觀察段；選定一組後加 --validate 檢查它在驗證段的結果。需先執行 update --since 與 events。",
    )
    trade_parser.add_argument("--validate", action="store_true",
                              help="只跑驗證段，需同時指定 --max-positions 與 --pick（只檢查觀察段選定的一組）")
    trade_parser.add_argument("--max-positions", type=int, metavar="N", help="驗證段使用的檔數上限")
    trade_parser.add_argument("--pick", metavar="PICK", help="驗證段使用的挑選方式，例：nearest_ma、volume_ratio、rev_yoy")
    trade_parser.add_argument("--rules-file", type=Path, metavar="PATH",
                              help="改用另一份規則檔，不影響每日推播（預設為 config/rules.yaml）")
    _add_universe(trade_parser)

    report_parser = commands.add_parser(
        "signal-report",
        help="訊號成績單：一週內推播的訊號，收盤是否仍成立與之後的表現（推播到研究頻道）",
        description="讀取 scan 記錄的訊號與報價快照，以收盤 K 棒重算訊號比對一致性，並以 13:10 現價計算之後的報酬，"
                    "推播到研究頻道（DISCORD_RESEARCH_WEBHOOK_URL）並輸出明細 CSV（設定在 config/research.yaml）。",
    )
    report_parser.add_argument("--end", type=_parse_date, metavar="YYYY-MM-DD",
                               help="期間的最後一天，期間為該週的週一到這一天（預設為上一週的週五）")
    report_parser.add_argument("--dry-run", action="store_true", help="只印在終端，不推播")

    market_parser = commands.add_parser(
        "market-update",
        help="全市場資料：補抓證交所、櫃買中心的每日行情與事件到 market.db（研究使用）",
        description="補抓上市、上櫃普通股的每日行情、報酬指數、除權息與減資，以及月營收、本益比與發行股數到 market.db"
                    "（設定在 config/research.yaml 的 market）。第一次從期間起點開始回補，中斷後重新執行會從中斷處繼續；只抓到昨天。",
    )
    market_parser.add_argument("--start", type=_parse_date, metavar="YYYY-MM-DD",
                               help="只查詢這一天以後（預設為 research.yaml 的 market.start）")
    market_parser.add_argument("--end", type=_parse_date, metavar="YYYY-MM-DD", help="只查詢到這一天（預設為昨天）")

    commands.add_parser(
        "market-check",
        help="全市場資料的品質報告（研究使用）",
        description="檢查 market.db：與 screener.db 重疊的價格、除權息與減資、報酬指數、異常值、下市與轉上市，"
                    "終端印出摘要，明細寫成 CSV（research.yaml 的 market.check_dir）。",
    )

    factor_parser = commands.add_parser(
        "factor-report",
        help="單因子研究：Rank IC、分位數報酬、換手率、產業中性前後（研究使用）",
        description="以全市場的動態股票池評估 research.yaml 的因子：終端印出摘要，輸出 summary.csv、ic.csv、decay.csv、"
                    "groups.csv 與 report.html（research.yaml 的 factors.output_dir）。需先執行 market-update。",
    )
    factor_parser.add_argument("--factors", type=_parse_ids, metavar="ID,ID", help="只跑指定的因子 id，以逗號分隔")

    portfolio_parser = commands.add_parser(
        "portfolio-backtest",
        help="組合回測：每月依因子換股，模擬一個帳戶（研究使用）",
        description="以全市場的動態股票池，每月依因子換股、模擬 30 萬元的帳戶，比較持股檔數與挑法（設定在 config/research.yaml "
                    "的 portfolio）。預設只跑觀察段；選定一組後加 --validate 檢查它在驗證段的結果。需先執行 market-update。",
    )
    portfolio_parser.add_argument("--validate", action="store_true",
                                  help="只跑驗證段，需同時指定 --factor、--top-n 與 --pick（只檢查觀察段選定的一組）")
    portfolio_parser.add_argument("--factor", metavar="ID", help="驗證段使用的因子，例：rev_yoy")
    portfolio_parser.add_argument("--top-n", type=int, metavar="N", help="驗證段使用的持股檔數")
    portfolio_parser.add_argument("--pick", metavar="PICK", help="驗證段使用的挑法，例：top_factor、top_value")

    track_parser = commands.add_parser(
        "portfolio-track",
        help="模擬組合：換股週產生名單並推播到研究頻道，不下單（研究使用）",
        description="結算上一次的名單、產生新名單並推播到研究頻道（DISCORD_RESEARCH_WEBHOOK_URL）；不是換股週就直接結束"
                    "（設定在 config/research.yaml 的 portfolio.track）。需先執行 market-update。",
    )
    track_parser.add_argument("--dry-run", action="store_true", help="只印在終端，不寫入、不推播")

    snapshot_parser = commands.add_parser(
        "factor-snapshot",
        help="因子快照：全部上市櫃普通股的營收年增與排名，供盤中推播顯示（研究使用）",
        description="由 market.db 的月營收計算全部上市櫃普通股最新一個月的營收年增與排名，寫到 settings.yaml 的 "
                    "factor_snapshot.path，scan 推播時讀取並顯示（PROJECT_PLAN.md D57、D58）。需先執行 market-update。",
    )
    snapshot_parser.add_argument("--dry-run", action="store_true", help="只印摘要與觀察清單的值，不寫檔")

    probe_parser = commands.add_parser(
        "rt-probe",
        help="Shioaji 實測：登入、合約、快照、歷史分 K 與逐筆成交（盤中即時系統）",
        description="登入 Shioaji 正式環境，依序執行 REALTIME_PLAN.md 7.1 的實測項目，結果寫成報告"
                    "（realtime.yaml 的 probe.output_dir）。只讀取行情。需要 .env 的 SHIOAJI_API_KEY、SHIOAJI_SECRET_KEY "
                    "與 realtime 依賴群組（shioaji）。",
    )
    probe_parser.add_argument("--tests", type=_parse_ids, metavar="T1,T2",
                              help="只執行指定的項目，以逗號分隔（T1 一定會執行）")
    probe_parser.add_argument("--date", type=_parse_date, metavar="YYYY-MM-DD",
                              help="查詢歷史資料的交易日（預設為最近一個已收盤的平日）")

    record_parser = commands.add_parser(
        "rt-record",
        help="盤中錄製：訂閱 Shioaji 的成交與五檔，原樣寫入當天的錄製檔（盤中即時系統）",
        description="開盤前啟動，訂閱觀察清單的成交（對照股另訂五檔），寫入 realtime.yaml 的 record.tick_dir/"
                    "YYYY-MM-DD.jsonl.gz，到 record.end_time 或按 Ctrl+C 為止。只讀取行情。",
    )
    record_parser.add_argument("--codes", type=_parse_ids, metavar="CODE,CODE",
                               help="只錄指定的股票（預設為觀察清單全部）")
    record_parser.add_argument("--until", type=_parse_time, metavar="HH:MM",
                               help="結束時間（預設為 realtime.yaml 的 record.end_time）")
    record_parser.add_argument("--connections", type=int, metavar="N",
                               help="連線數（預設為 realtime.yaml 的 record.connections）")

    bars_parser = commands.add_parser(
        "rt-bars",
        help="組 K 棒、算四條線，輸出和台股大學堂對照用的清單（盤中即時系統）",
        description="以錄製檔、Shioaji 的歷史逐筆成交或歷史分 K 組 1／3／5 分 K、算 3MA、5MA、均價線與 VP，"
                    "和 Shioaji 的歷史分 K 比對，輸出每分鐘的 CSV 與對照清單（realtime.yaml 的 bars.output_dir）。",
    )
    bars_parser.add_argument("--date", type=_parse_date, metavar="YYYY-MM-DD",
                             help="交易日（預設為最近一個已收盤的平日）")
    bars_parser.add_argument("--codes", type=_parse_ids, metavar="CODE,CODE",
                             help="股票代號（預設為 realtime.yaml 的 compare_codes）")
    bars_parser.add_argument("--source", choices=("kbars", "ticks", "record"),
                             help="A 的來源：record 錄製檔、ticks 歷史逐筆成交、kbars 歷史分 K"
                                  "（預設：有當天的錄製檔就用 record，否則 kbars）")

    backfill_parser = commands.add_parser(
        "rt-backfill",
        help="回補歷史 1 分 K 到 intraday.db，接近流量上限時停止（盤中即時系統）",
        description="向 Shioaji 查詢觀察清單的歷史 1 分 K（screener.db 有日 K 的日子，由新到舊），寫入 realtime.yaml 的 "
                    "backfill.db_path；當天的流量用到 backfill.traffic_stop_mb 就停止，下次從缺的股日繼續"
                    "（REALTIME_PLAN.md 7.2 第 3 點）。只讀取行情。",
    )
    backfill_parser.add_argument("--codes", type=_parse_ids, metavar="CODE,CODE",
                                 help="只回補指定的股票（預設為觀察清單全部；--case 時為案例股的代號）")
    backfill_parser.add_argument("--start", type=_parse_date, metavar="YYYY-MM-DD",
                                 help="只回補這天以後（預設為 backfill.start）")
    backfill_parser.add_argument("--end", type=_parse_date, metavar="YYYY-MM-DD",
                                 help="只回補這天以前（預設為 screener.db 的最後一天）")
    backfill_parser.add_argument("--case", action="store_true",
                                 help="只回補不在觀察清單的案例股（backfill.cases，L20）")
    backfill_parser.add_argument("--dry-run", action="store_true",
                                 help="只列出要查的區間與預估流量，不登入、不查詢、不寫入")

    check_parser = commands.add_parser(
        "rt-check",
        help="1 分 K 的品質檢查：合起來和 screener.db 的日 K 比對（盤中即時系統）",
        description="intraday.db 的 1 分 K 每檔每天合起來，和 screener.db 的日 K 比對開高低收與量，列出缺漏與格式的檢查，"
                    "輸出到 realtime.yaml 的 check.output_dir（REALTIME_PLAN.md 7.2 第 4 點）。不登入 Shioaji。",
    )
    check_parser.add_argument("--codes", type=_parse_ids, metavar="CODE,CODE",
                              help="只檢查指定的股票（預設為觀察清單全部；指定時不更新排除清單 excluded.csv）")

    backtest_rt_parser = commands.add_parser(
        "rt-backtest",
        help="當沖回測：以 intraday.db 的 1 分 K 回測 daytrade.yaml 的規則（盤中即時系統）",
        description="daytrade.yaml 的 rules 中啟用的規則（或 --rules 指定的規則）在每個股日回測：訊號成立的下一根 1 分 K "
                    "開盤成交、強制平倉、成本與三種滑價，排除 rt-check 的排除清單；輸出到 realtime.yaml 的 "
                    "backtest.output_dir（REALTIME_PLAN.md 7.2 第 6 點）。不登入 Shioaji。結果只描述統計，不構成投資建議。",
    )
    backtest_rt_parser.add_argument("--rules", type=_parse_ids, metavar="ID,ID",
                                    help="規則 id（daytrade.yaml 的 rules；預設為 enabled 的規則）")
    backtest_rt_parser.add_argument("--codes", type=_parse_ids, metavar="CODE,CODE",
                                    help="只回測指定的股票（預設為觀察清單全部）")
    backtest_rt_parser.add_argument("--start", type=_parse_date, metavar="YYYY-MM-DD", help="只回測這天以後")
    backtest_rt_parser.add_argument("--end", type=_parse_date, metavar="YYYY-MM-DD", help="只回測這天以前")

    volume_parser = commands.add_parser(
        "rt-volume",
        help="D52 的兩個研究：早盤量與量能曲線（盤中即時系統）",
        description="以 intraday.db 的 1 分 K 研究早盤量（跳空、盤整且站上月線、早盤量 ÷ 昨量，當天以回測工具算到收盤，"
                    "之後的超額報酬）與量能曲線（累積量 ÷ 全天量、13:10 的預估全日量）；輸出到 realtime.yaml 的 "
                    "volume.output_dir（REALTIME_PLAN.md 7.2 第 7 點）。不登入 Shioaji。結果只描述統計，不構成投資建議。",
    )
    volume_parser.add_argument("--codes", type=_parse_ids, metavar="CODE,CODE",
                               help="只研究指定的股票（預設為觀察清單全部）")

    analyze_parser = commands.add_parser(
        "analyze",
        help="輸出指定股票的轉折點與趨勢",
        description="以資料庫的日 K 計算轉折點與趨勢並印出，供檢查分析結果。",
    )
    analyze_parser.add_argument("codes", nargs="+", metavar="CODE", help="股票代號，可多個")
    analyze_parser.add_argument(
        "--date",
        type=_parse_date,
        metavar="YYYY-MM-DD",
        help="以該日日 K 當作「今日」（預設為資料庫最後一筆）",
    )
    return parser


def _add_universe(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--universe", choices=("watchlist", "market"), default="watchlist",
                        help="watchlist：觀察清單（預設）；market：全市場的動態股票池（market.db，"
                             "設定在 research.yaml 的 market），並與觀察清單並列")


def _parse_ids(value: str) -> list[str]:
    ids = [part.strip() for part in value.split(",") if part.strip()]
    if not ids:
        raise argparse.ArgumentTypeError("至少要有一個 id")
    return ids


def _parse_time(value: str) -> time:
    try:
        return time.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"時間格式應為 HH:MM：{value}") from None


def _parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"日期格式應為 YYYY-MM-DD：{value}") from None


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    # 先只載入 settings.yaml：有了 log 與 Discord 的設定，其他設定檔有錯時才能記錄並推送錯誤通知（D62）。
    # settings.yaml 本身有錯時兩者都沒有，只能印在終端。
    try:
        settings = load_settings(args.config_dir / "settings.yaml")
    except ConfigError as exc:
        print(f"設定檔錯誤：{exc}", file=sys.stderr)
        return EXIT_CONFIG_ERROR

    log_file = setup_logging(settings.log_dir, verbose=args.verbose)
    logger.info("執行 %s，log 寫入 %s", args.command, log_file)
    started_at = datetime.now()

    secrets = load_secrets(ENV_FILE)
    try:
        notifier = _notifier(args, settings.discord, secrets)
    except ConfigError as exc:
        logger.error("設定錯誤：%s", exc)
        return EXIT_CONFIG_ERROR

    try:
        config = load_config(args.config_dir, settings=settings)
        logger.info("觀察清單 %d 檔", len(config.watchlist.stocks))
        if args.command == "update":
            daily_update.run(config, secrets, since=args.since)
        elif args.command == "scan":
            intraday_scan.run(config, replay=args.replay, notifier=notifier)
        elif args.command == "analyze":
            analyze.run(config, args.codes, as_of=args.date)
        elif args.command.startswith("rt-"):
            _run_realtime(args, config)
        else:
            _run_research(args, config, secrets, notifier)
    except ConfigError as exc:                 # 例：watchlist.yaml、rules.yaml 有錯，或規則 id、參數錯誤（建立規則時才會發現）
        logger.error("設定檔錯誤：%s", exc)
        _notify_failure(notifier, args, started_at, f"設定檔錯誤：{exc}", log_file)
        return EXIT_CONFIG_ERROR
    except JobFailed as exc:
        logger.error("%s", exc)
        _notify_failure(notifier, args, started_at, str(exc), log_file)
        return EXIT_FAILED
    except Exception as exc:
        logger.exception("執行 %s 失敗", args.command)
        _notify_failure(notifier, args, started_at, f"{type(exc).__name__}: {exc}", log_file)
        return EXIT_FAILED
    return EXIT_OK


def _run_research(args: argparse.Namespace, config: AppConfig, secrets: Secrets, notifier: Notifier | None) -> None:
    """研究指令：程式與研究設定在這裡才匯入、載入（PROJECT_PLAN.md 10.4）。"""
    if args.command == "events":
        from screener.jobs import corporate_events

        corporate_events.run(config, load_research_config(args.config_dir / "research.yaml"), secrets)
    elif args.command == "signal-report":
        from screener.jobs import signal_report

        signal_report.run(config, load_research_config(args.config_dir / "research.yaml"), end=args.end,
                          notifier=notifier)
    elif args.command == "market-update":
        from screener.jobs import market_update

        market_update.run(config, load_research_config(args.config_dir / "research.yaml"), secrets,
                          start=args.start, end=args.end)
    elif args.command == "market-check":
        from screener.jobs import market_check

        market_check.run(config, load_research_config(args.config_dir / "research.yaml"))
    elif args.command == "factor-report":
        from screener.jobs import factor_report     # 需要研究套件 plotly

        factor_report.run(config, load_research_config(args.config_dir / "research.yaml"),
                          load_backtest_config(args.config_dir / "backtest.yaml"), factor_ids=args.factors)
    elif args.command == "portfolio-backtest":
        from screener.jobs import portfolio_backtest    # 需要研究套件 plotly

        portfolio_backtest.run(config, load_research_config(args.config_dir / "research.yaml"),
                               load_backtest_config(args.config_dir / "backtest.yaml"), validate=args.validate,
                               factor=args.factor, top_n=args.top_n, pick=args.pick)
    elif args.command == "portfolio-track":
        from screener.jobs import portfolio_track       # 需要研究套件 plotly

        portfolio_track.run(config, load_research_config(args.config_dir / "research.yaml"),
                            load_backtest_config(args.config_dir / "backtest.yaml"), notifier=notifier)
    elif args.command == "factor-snapshot":
        from screener.jobs import factor_snapshot

        factor_snapshot.run(config, load_research_config(args.config_dir / "research.yaml"), dry_run=args.dry_run)
    elif args.command == "trade-backtest":
        from screener.jobs import trade_backtest    # 需要研究套件 plotly

        rules_file = args.rules_file or args.config_dir / "rules.yaml"
        backtest_config = load_backtest_config(args.config_dir / "backtest.yaml")
        needs_research = args.universe == "market" or bool(backtest_config.trade.factor_picks)    # 因子挑選讀 market.db
        trade_backtest.run(config, backtest_config,
                           rules=load_rules(rules_file), rules_label=str(rules_file), validate=args.validate,
                           max_positions=args.max_positions, pick=args.pick, universe=args.universe,
                           research=load_research_config(args.config_dir / "research.yaml") if needs_research else None)
    else:
        from screener.jobs import backtest      # 需要研究套件 plotly

        rules_file = args.rules_file or args.config_dir / "rules.yaml"
        backtest.run(config, load_backtest_config(args.config_dir / "backtest.yaml"),
                     rules=load_rules(rules_file), rules_label=str(rules_file), rule_ids=args.rules,
                     start=args.start, end=args.end, horizon=args.horizon, universe=args.universe,
                     research=_market_research(args))


def _run_realtime(args: argparse.Namespace, config: AppConfig) -> None:
    """盤中即時系統的指令：程式與設定在這裡才匯入、載入（REALTIME_PLAN.md 4.2）。"""
    from screener.realtime.config import load_daytrade_config, load_realtime_config, load_shioaji_keys

    realtime = load_realtime_config(args.config_dir / "realtime.yaml")
    daytrade = load_daytrade_config(args.config_dir / "daytrade.yaml")
    if args.command == "rt-probe":
        from screener.jobs import rt_probe

        rt_probe.run(config, realtime, daytrade, load_shioaji_keys(ENV_FILE), tests=args.tests, day=args.date)
    elif args.command == "rt-record":
        from screener.jobs import rt_record

        rt_record.run(config, realtime, load_shioaji_keys(ENV_FILE), codes=args.codes, until=args.until,
                      connections=args.connections)
    elif args.command == "rt-bars":
        from screener.jobs import rt_bars, rt_probe

        rt_bars.run(config, realtime, daytrade, load_shioaji_keys(ENV_FILE),
                    day=args.date or rt_probe.default_probe_day(datetime.now()), codes=args.codes, source=args.source)
    elif args.command == "rt-backfill":
        from screener.jobs import rt_backfill

        keys = None if args.dry_run else load_shioaji_keys(ENV_FILE)    # --dry-run 不登入，不需要金鑰
        rt_backfill.run(config, realtime, daytrade, keys, codes=args.codes, start=args.start, end=args.end,
                        case=args.case, dry_run=args.dry_run)
    elif args.command == "rt-check":
        from screener.jobs import rt_check

        rt_check.run(config, realtime, daytrade, codes=args.codes)
    elif args.command == "rt-backtest":
        from screener.jobs import rt_backtest

        rt_backtest.run(config, realtime, daytrade, rules=args.rules, codes=args.codes, start=args.start, end=args.end)
    elif args.command == "rt-volume":
        from screener.jobs import rt_volume

        rt_volume.run(config, realtime, daytrade, codes=args.codes)
    else:
        raise AssertionError(f"未處理的指令：{args.command}")


def _market_research(args: argparse.Namespace) -> ResearchConfig | None:
    """--universe market 才需要 research.yaml（market 區塊）。"""
    return load_research_config(args.config_dir / "research.yaml") if args.universe == "market" else None


def _notifier(args: argparse.Namespace, settings: DiscordSettings, secrets: Secrets) -> Notifier | None:
    """scan 推播結果與錯誤通知；update 只推錯誤通知（D30）；signal-report 的結果與錯誤通知都推到研究頻道（D43）；
    portfolio-track 同 signal-report；market-update（每週排程，R9）與 factor-snapshot（每週排程，R41）只把錯誤通知推到
    研究頻道，未設定時只記錄在 log；其餘指令與 --dry-run 不推播。"""
    if args.command in ("signal-report", "portfolio-track"):
        if args.dry_run:
            return None
        if not secrets.discord_research_webhook_url:
            what = "成績單" if args.command == "signal-report" else "模擬組合"
            raise ConfigError(f"未設定 DISCORD_RESEARCH_WEBHOOK_URL（.env），無法推播{what}；"
                              "只要在終端查看請加上 --dry-run")
        return DiscordWebhook(settings, secrets.discord_research_webhook_url, env_name="DISCORD_RESEARCH_WEBHOOK_URL")

    if args.command == "market-update" or (args.command == "factor-snapshot" and not args.dry_run):
        if secrets.discord_research_webhook_url:
            return DiscordWebhook(settings, secrets.discord_research_webhook_url,
                                  env_name="DISCORD_RESEARCH_WEBHOOK_URL")
        logger.warning("未設定 DISCORD_RESEARCH_WEBHOOK_URL（.env），失敗時不會推送錯誤通知")
        return None

    pushes_results = args.command == "scan" and not args.dry_run
    if not (pushes_results or args.command == "update"):
        return None
    if secrets.discord_webhook_url:
        return DiscordWebhook(settings, secrets.discord_webhook_url)
    if pushes_results:
        raise ConfigError("未設定 DISCORD_WEBHOOK_URL（.env），無法推播；只要在終端查看結果請加上 --dry-run")
    logger.warning("未設定 DISCORD_WEBHOOK_URL（.env），失敗時不會推送錯誤通知")
    return None


def _notify_failure(notifier: Notifier | None, args: argparse.Namespace, started_at: datetime, detail: str,
                    log_file: Path) -> None:
    """推送錯誤通知，避免使用者誤以為只是沒有訊號（PROJECT_PLAN.md 7.2）。推送失敗時只記錄在 log。"""
    if notifier is None:
        return
    if args.command == "update":
        job = "盤後更新"
    elif args.command == "signal-report":
        job = "訊號成績單"
    elif args.command == "market-update":
        job = "全市場資料更新"
    elif args.command == "portfolio-track":
        job = "模擬組合"
    elif args.command == "factor-snapshot":
        job = "因子快照"
    else:
        job = f"回放 {args.replay}" if args.replay else "盤中選股"
    title = f"{job}執行失敗（{started_at:%Y-%m-%d %H:%M}）"
    try:
        notifier.send(format_failure(title, detail, log_file, MESSAGE_LIMIT))
    except NotifyError as exc:
        logger.error("錯誤通知推送失敗：%s", exc)
    else:
        logger.info("已推送錯誤通知")


if __name__ == "__main__":
    sys.exit(main())
