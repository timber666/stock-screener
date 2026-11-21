"""MIS 即時報價（PROJECT_PLAN.md 8.2）。

tests/fixtures/mis_20261030.json 是實際回應（2026-10-31 週六查詢，回傳 10/30 收盤後的資料），
依序為 2330 台積電、2308 台達電（跌停鎖死，沒有買單）、6488 環球晶（上櫃），以及不存在的代號 9999。

tests/fixtures/mis_20261102_1312.json 是盤中的實際回應（2026-11-02 13:12:36）：2330、2308 的 `z` 有值；
2317、2454、6488、3105、6221 的 `z` 為 "-"（最近一次更新只有掛單變動），最後一筆成交記在 `trade`。
"""

import copy
import json
from dataclasses import replace
from datetime import date
from typing import Any

import pytest
import requests

from conftest import FIXTURES_DIR, FakeResponse, FakeSession, FakeTime
from screener.config import MisSettings
from screener.data.base import DataSourceError
from screener.data.mis import API_URL, MisClient
from screener.models import MARKET_INDICES, IndexQuote, Market, PriceSubstitute, Quote, StockInfo

SETTINGS = MisSettings(timeout_sec=10, retry=2, retry_backoff_sec=3, request_interval_sec=3, batch_size=50,
                       missing_price_retry=1, missing_price_wait_sec=5)
REAL_BODY: dict[str, Any] = json.loads((FIXTURES_DIR / "mis_20261030.json").read_text(encoding="utf-8"))
INTRADAY_BODY: dict[str, Any] = json.loads((FIXTURES_DIR / "mis_20261102_1312.json").read_text(encoding="utf-8"))


def stock(code: str, market: Market = Market.TSE) -> StockInfo:
    return StockInfo(code=code, name=f"股{code}", market=market, group="半導體", subcategory="製造")


REAL_STOCKS = [stock("2330"), stock("2308"), stock("6488", Market.OTC), stock("9999")]


def record(code: str, **overrides: str) -> dict[str, Any]:
    """取自實際回應的一筆資料，可覆寫欄位。"""
    (found,) = [r for r in REAL_BODY["msgArray"] if r["c"] == code]
    return {**copy.deepcopy(found), **overrides}


def body(*records: dict[str, Any]) -> FakeResponse:
    return FakeResponse(200, {**REAL_BODY, "msgArray": list(records)})


def make_client(session: FakeSession, timer: FakeTime | None = None, **settings: Any) -> MisClient:
    timer = timer or FakeTime()
    return MisClient(replace(SETTINGS, **settings), session=session, sleep=timer.sleep, clock=timer.clock)


# --- 請求與轉換 -------------------------------------------------------------

def test_parses_real_response() -> None:
    quotes = make_client(FakeSession(FakeResponse(200, REAL_BODY))).fetch_quotes(REAL_STOCKS)

    assert quotes["2330"] == Quote(code="2330", date=date(2026, 10, 30), open=2380.0, high=2380.0, low=2360.0,
                                   last=2370.0, prev_close=2415.0, volume=29562, best_bid=2365.0,
                                   best_ask=2370.0)
    assert quotes["6488"].last == 756.0 and quotes["6488"].volume == 8913
    assert quotes["2308"].best_bid is None          # 跌停鎖死時 b 為 "-"
    assert quotes["2308"].best_ask == 1335.0        # 賣價即跌停價
    assert "9999" not in quotes                     # 不存在的代號回傳 c 為空字串的資料


def test_sends_market_prefixed_codes_and_timeout() -> None:
    session = FakeSession(FakeResponse(200, REAL_BODY))

    make_client(session).fetch_quotes(REAL_STOCKS)

    (call,) = session.calls
    assert call["url"] == API_URL
    assert call["params"] == {"ex_ch": "tse_2330.tw|tse_2308.tw|otc_6488.tw|tse_9999.tw", "json": "1", "delay": "0"}
    assert call["timeout"] == SETTINGS.timeout_sec


def test_stocks_are_queried_in_batches_spaced_by_request_interval() -> None:
    timer = FakeTime()
    session = FakeSession(body(record("2330"), record("2308")), body(record("6488")))

    quotes = make_client(session, timer, batch_size=2).fetch_quotes(REAL_STOCKS[:3])

    assert [call["params"]["ex_ch"] for call in session.calls] == ["tse_2330.tw|tse_2308.tw", "otc_6488.tw"]
    assert timer.sleeps == [SETTINGS.request_interval_sec]
    assert set(quotes) == {"2330", "2308", "6488"}


def test_dash_means_no_value() -> None:
    no_trade = record("2330", o="-", h="-", l="-", z="-", v="-", b="-", a="-")
    del no_trade["trade"]

    quote = make_client(FakeSession(body(no_trade))).fetch_quotes([stock("2330")])["2330"]

    fields = (quote.open, quote.high, quote.low, quote.last, quote.volume, quote.best_bid, quote.best_ask)
    assert fields == (None,) * 7
    assert quote.prev_close == 2415.0


@pytest.mark.parametrize(
    ("bid", "ask", "best_bid", "best_ask"),
    [("-", "0.0000_1335.0000_1340.0000_", None, 1335.0),
     ("0.0000_1500.0000_1495.0000_", "-", 1500.0, None),
     ("-", "0.0000_", None, None)],
    ids=["limit-down-lock", "limit-up-lock", "only-zero-price"],
)
def test_zero_price_level_is_skipped(bid: str, ask: str, best_bid: float | None, best_ask: float | None) -> None:
    # 盤中鎖死時第一檔的價格是 0.0000，第二檔才是實際價格（2026-11-03～06 實測 94 檔次，例：1303 的賣價
    # "0.0000_271.0000_271.5000_"，第二檔即跌停價）
    quote = make_client(FakeSession(body(record("2308", b=bid, a=ask)))).fetch_quotes([stock("2308")])["2308"]

    assert (quote.best_bid, quote.best_ask) == (best_bid, best_ask)


def test_limit_down_lock_without_trade_price_uses_the_ask() -> None:
    # 跌停鎖死、沒有買單，成交價也拿不到時，替代價是賣價（D28），不可以因為第一檔是 0.0000 而不評估
    locked = record("2308", z="-", b="-", a="0.0000_1335.0000_1340.0000_", trade={"t": "13:10:00", "v": 1, "z": "-"})

    quote = make_client(FakeSession(body(locked))).fetch_quotes([stock("2308")])["2308"]

    assert quote.current_price() == (1335.0, PriceSubstitute.BEST_ASK)


def test_last_price_falls_back_to_last_trade_during_session() -> None:
    # 盤中 z 為 "-" 只代表最近一次更新沒有成交；最後一筆成交在 trade.z（D47）
    stocks = [stock("2330"), stock("2317"), stock("2454"), stock("6488", Market.OTC)]

    quotes = make_client(FakeSession(FakeResponse(200, INTRADAY_BODY))).fetch_quotes(stocks)

    assert quotes["2330"].last == 2340.0                 # z 有值時直接使用
    assert quotes["2317"].last == 251.0                  # z 為 "-"，最後一筆成交 13:12:05
    assert quotes["2454"].last == 4010.0                 # 最後一筆成交在 13:08:46，仍是最新的成交價
    assert (quotes["6488"].last, quotes["6488"].best_bid) == (752.0, 753.0)   # 買價可能高於最後成交價


@pytest.mark.parametrize("trade", [{"t": "13:10:00", "v": 1, "z": "-", "ft": 20}, None],
                         ids=["trade-without-price", "no-trade-field"])
def test_no_last_price_when_neither_z_nor_trade_has_one(trade: dict[str, Any] | None) -> None:
    no_price = record("2330", z="-")
    if trade is None:
        del no_price["trade"]
    else:
        no_price["trade"] = trade

    quote = make_client(FakeSession(body(no_price))).fetch_quotes([stock("2330")])["2330"]

    assert quote.last is None and quote.best_bid == 2365.0   # 盤中掃描再改用替代價（8.2）


def test_records_for_codes_not_requested_are_ignored() -> None:
    quotes = make_client(FakeSession(body(record("2330"), record("6488")))).fetch_quotes([stock("2330")])

    assert set(quotes) == {"2330"}


def test_raw_record_is_kept_for_archiving() -> None:
    # 盤中掃描推播後把原始資料列存檔（D46）：五檔價量、漲跌停價等未解析的欄位都保留
    (raw,) = [r for r in INTRADAY_BODY["msgArray"] if r["c"] == "2330"]

    quote = make_client(FakeSession(FakeResponse(200, INTRADAY_BODY))).fetch_quotes([stock("2330")])["2330"]

    assert quote.raw == raw and quote.raw["f"] == "425_729_314_270_208_" and quote.raw["u"] == "2605.0000"
    assert quote == replace(quote, raw=None)              # 比較報價時不看原始資料列


# --- 錯誤與重試 -------------------------------------------------------------

@pytest.mark.parametrize(
    "failure",
    [requests.ConnectionError("reset"), requests.Timeout("timed out"), FakeResponse(503, text="busy"),
     FakeResponse(200, text="<html>busy</html>")],
    ids=["connection-error", "timeout", "server-error", "not-json"],
)
def test_transient_failure_is_retried_with_backoff(failure: FakeResponse | Exception) -> None:
    timer = FakeTime()
    session = FakeSession(failure, FakeResponse(200, REAL_BODY))

    quotes = make_client(session, timer).fetch_quotes(REAL_STOCKS)

    assert len(quotes) == 3
    assert timer.sleeps == [SETTINGS.retry_backoff_sec]


def test_gives_up_after_configured_retries() -> None:
    session = FakeSession(*[requests.Timeout("timed out")] * 3)

    with pytest.raises(DataSourceError, match="MIS 2330～9999（4 檔） 請求失敗，已重試 2 次"):
        make_client(session).fetch_quotes(REAL_STOCKS)


def test_uri_too_long_suggests_smaller_batch_size() -> None:
    # 實測：一次查 290 檔時回 HTTP 414 與一段 HTML
    session = FakeSession(FakeResponse(414, text="<!DOCTYPE html>"))

    with pytest.raises(DataSourceError, match="調小 settings.yaml 的 mis.batch_size"):
        make_client(session).fetch_quotes(REAL_STOCKS)

    assert len(session.calls) == 1


@pytest.mark.parametrize(
    "response",
    [FakeResponse(200, {**REAL_BODY, "rtcode": "9999", "rtmessage": "error"}),
     FakeResponse(200, {"rtcode": "0000"})],
    ids=["error-rtcode", "no-msgArray"],
)
def test_unexpected_body_is_rejected(response: FakeResponse) -> None:
    session = FakeSession(response)

    with pytest.raises(DataSourceError, match="MIS 回應"):
        make_client(session).fetch_quotes(REAL_STOCKS)

    assert len(session.calls) == 1


def test_malformed_record_is_rejected() -> None:
    with pytest.raises(DataSourceError, match="2330 的報價格式不符"):
        make_client(FakeSession(body(record("2330", z="abc")))).fetch_quotes([stock("2330")])


# --- 大盤指數（PROJECT_PLAN.md 14.3）------------------------------------------
# tests/fixtures/mis_index_20261120.json 是實際回應（2026-11-21 週六查詢，回傳 11/20 收盤後的資料）：
# 加權 t00、櫃買 o00。指數沒有 v、b、a 欄位。

INDEX_BODY: dict[str, Any] = json.loads((FIXTURES_DIR / "mis_index_20261120.json").read_text(encoding="utf-8"))


def index_record(mis_code: str, **overrides: str) -> dict[str, Any]:
    (found,) = [r for r in INDEX_BODY["msgArray"] if r["c"] == mis_code]
    return {**copy.deepcopy(found), **overrides}


def test_parses_real_index_response() -> None:
    session = FakeSession(FakeResponse(200, INDEX_BODY))

    quotes = make_client(session).fetch_index_quotes(MARKET_INDICES)

    (call,) = session.calls
    assert call["params"] == {"ex_ch": "tse_t00.tw|otc_o00.tw", "json": "1", "delay": "0"}
    assert quotes["TAIEX"] == IndexQuote(code="TAIEX", date=date(2026, 11, 20), open=37646.13, high=37646.13,
                                         low=35738.68, last=36033.29, prev_close=38426.89)
    assert quotes["TPEx"] == IndexQuote(code="TPEx", date=date(2026, 11, 20), open=280.79, high=280.79,
                                        low=262.77, last=263.31, prev_close=285.33)
    assert {"v", "b", "a"}.isdisjoint(quotes["TAIEX"].raw)        # 原始資料列保留，供存檔（D46）


def test_index_dash_means_no_value_and_unknown_codes_are_ignored() -> None:
    session = FakeSession(FakeResponse(200, {**INDEX_BODY, "msgArray": [
        index_record("t00", z="-", o="-"), {**index_record("o00"), "c": ""}]}))

    quotes = make_client(session).fetch_index_quotes(MARKET_INDICES)

    assert quotes["TAIEX"].last is None and quotes["TAIEX"].open is None
    assert "TPEx" not in quotes


def test_malformed_index_record_is_rejected() -> None:
    broken = index_record("t00")
    del broken["y"]

    with pytest.raises(DataSourceError, match="加權指數的報價格式不符"):
        make_client(FakeSession(FakeResponse(200, {**INDEX_BODY, "msgArray": [broken]}))).fetch_index_quotes(
            MARKET_INDICES)
