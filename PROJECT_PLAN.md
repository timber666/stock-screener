# 台股技術面盤中選股系統：專案規劃書

> 版本：v0.49（2026-12-10）｜狀態：開發中（M0–M7 完成；多方的進場規則已接到推播標示（5.5），進出場規則用於交易回測（5.4、`RESEARCH_PLAN.md` 4.2），空方的進出場先不做（D55）；M8 全市場資料完成，見 `RESEARCH_PLAN.md` 4.3；M9 單因子研究完成，見 `RESEARCH_PLAN.md` 4.4、4.5；M10 組合回測與模擬組合完成，見 `RESEARCH_PLAN.md` 4.6；M11 回饋到每日選股完成：推播顯示營收年增（D57、D58）；交易回測的因子挑選沒有一致的改善，因子不成為篩選規則，見 `RESEARCH_PLAN.md` 4.7、R43；M12 起的盤中即時系統：M12 Shioaji 接入與實測完成，見 `REALTIME_PLAN.md` 7.1、D59；M13 盤中資料研究完成，見 `REALTIME_PLAN.md` 7.2；推播與成績單顯示大盤指數：完成，見 14.3、D60；13:10 的爆量改用預估全日量：2026-12-07 起執行，見 14.4、D63）
>
> 本文件是每日選股系統與共用部分的單一事實來源；研究功能（M7 起）的規劃在 `RESEARCH_PLAN.md`，盤中即時系統（M12 起）的規劃在 `REALTIME_PLAN.md`，三者的邊界見 10.4。實作前請完整閱讀。標記「⚠️ 待確認」的項目是使用者尚未拍板的決定：請採用文中預設值，並保持可在設定檔調整，不要自行改變規則語意。已拍板的決定記錄在第 15 節，不需要再次詢問。

---

## 0. 給 Claude 的閱讀指引

- 交易規則（第 3–5 節）以本文件的定義為準。需求與本文件衝突，或定義不足以寫成程式時，先停下來詢問，不要自行詮釋。
- 所有可調整的數字（均線天數、量比、天數區間等）一律放在設定檔，不可寫死在程式中。
- 進場規則（5.5）用於推播標示與交易回測。出場規則（5.4）只用於交易回測：每日的 `scan`、`update` 不使用，也不推播；要接到每日推播時先和使用者確認。
- 不使用付費 API，不做自動下單。下單是否要做由使用者決定（`REALTIME_PLAN.md` M16），決定前不實作。
- 這是作品集專案：程式碼品質、測試、README 與本文件同等重要。
- 規則或架構有變更時，同步更新本文件的對應章節與第 16 節變更紀錄。
- 研究功能（M7 起）另讀 `RESEARCH_PLAN.md`。每日系統與研究功能的邊界（10.4）必須遵守：任何會讓每日的 `scan`、`update` 依賴研究程式、研究設定或研究套件的修改都不允許。
- 盤中即時系統（M12 起）另讀 `REALTIME_PLAN.md`。邊界同樣適用（10.4）：每日的 `scan`、`update` 不可依賴即時系統的程式、設定或套件。

---

## 1. 專案概述

### 1.1 目標

以技術分析為主，依使用者自訂的選股邏輯，在**收盤前**快速篩選觀察清單中符合型態的股票並推播到 Discord，讓使用者在 13:30 收盤前有時間做決策。

### 1.2 使用情境

- 每個交易日 **13:10** 自動執行盤中掃描（時間可調）。
- 盤後由另一支程式更新歷史日 K 到本地資料庫。
- 掃描結果依「族群」分組推送到 Discord。

M7 起在同一個專案進行量化研究：驗證哪些選股依據在台股真的有用，驗證過的依據回饋到每日選股（`RESEARCH_PLAN.md`，D42）。

M12 起規劃盤中即時系統：以永豐金證券的 Shioaji API 接收即時報價，依使用者的當沖規則，在本機的看盤網頁列出符合條件的股票（`REALTIME_PLAN.md`，D59）。13:10 的盤中掃描與推播不變。

### 1.3 作品集展示重點

- 模組化、設定驅動的規則引擎（規則可插拔）
- 雙資料管線：盤後批次＋盤中即時
- 可測試的技術分析邏輯（轉折點、趨勢、觸發規則）
- 清楚的文件與架構

---

## 2. 範圍與非目標

| 範圍內 | 非目標（目前不做） |
|---|---|
| 台股上市、上櫃股票 | 興櫃、ETF、權證 |
| 使用者自選的觀察清單（以科技股為主）；研究功能使用全市場資料（`RESEARCH_PLAN.md`） | 每日推播掃描全市場 |
| 自訂分類（見 9.1）：產業鏈位置（族群 › 子分類，一檔一個）；只用於顯示與分組 | 分類參與篩選（例：族群轉強）、自動匯入官方產業分類、題材標籤（D31） |
| 盤中掃描結果推播 Discord；研究的定期報告推播到另一個 Discord 頻道（D43） | 每日選股的盤後推播、每日選股的網頁介面（盤中即時系統的看盤網頁見 `REALTIME_PLAN.md`） |
| 觸發訊號：多方與空方（D26）；推播標示符合進場（D54）、顯示只供參考的營收年增（D58）與大盤指數（D60）；訊號回測（M6，見 14.1）；交易回測（研究，`RESEARCH_PLAN.md` 4.2） | 推播出場訊號（規則已定義，見 5.4） |
| 盤中即時系統（M12 起，`REALTIME_PLAN.md`，D59，取代 D52）：Shioaji 即時報價、使用者的當沖規則、本機看盤網頁 | 自動下單（由使用者決定，`REALTIME_PLAN.md` M16；研究的定期再平衡組合回測見 `RESEARCH_PLAN.md` M10） |

---

## 3. 名詞定義

所有規則用語以下表為準。「現價」指盤中掃描時的最新成交價（見第 6 節）；「今日」的數值在盤中都以暫定 K 棒計算。

| 名詞 | 定義 | 參數／預設 |
|---|---|---|
| MA*n* | 最近 n 根 K 棒收盤價的簡單移動平均；盤中計算時包含今日暫定 K 棒 | — |
| 月線 | MA20 | — |
| 昨收 | 今日前一根 K 棒的收盤價（來自資料庫）。所有規則都用此值；Discord 顯示的漲跌幅另用 MIS 參考價，見第 11 節 | — |
| 紅 K | 現價（收盤）> 開盤 | — |
| 黑 K | 現價（收盤）< 開盤 | — |
| 長紅 | 紅 K，且 (現價 − 開盤) / 昨收 ≥ `min_body_pct` | 3% |
| 長黑 | 黑 K，且 (開盤 − 現價) / 昨收 ≥ `min_body_pct` | 3% |
| 爆量 | 今日成交量 ≥ 昨日成交量 × `volume_ratio`。盤中的今日成交量用預估全日量（第 6 節、D63），回放與回測用日 K 的全天量。昨日成交量為 0 張時算不出量比，視為不成立（D23、D39） | 1.3（D29） |
| 突破 MA*n* | 昨收 ≤ 昨日 MA*n*，且現價 > 今日 MA*n* | — |
| 跌破 MA*n* | 昨收 ≥ 昨日 MA*n*，且現價 < 今日 MA*n*（與「突破」對稱） | — |
| 站上 MA*n* | 現價 > 今日 MA*n* | — |
| 在 MA*n* 之下 | 現價 < 今日 MA*n*。現價剛好等於 MA*n* 時，既不算站上也不算在之下 | — |
| MA*n* 上揚 | 今日 MA*n* > 昨日 MA*n*。算不出來時視為不成立（D23） | — |
| 過昨高 | 現價 > 昨日最高價 | — |
| 前高 | 不含今日，最近 `high_lookback_days` 根 K 棒的最高價；今日之前不足這麼多根時視為算不出（D23） | 40（約兩個月） |
| 前低 | 不含今日，最近 `low_lookback_days` 根 K 棒的最低價；不足時同樣視為算不出 | 40 |
| 三線多排 | MA5 > MA10 > MA20 | — |
| 三線空排 | MA5 < MA10 < MA20 | — |
| 頭／底 | 以收盤價計算的轉折點，定義見 4.1 | — |

---

## 4. 趨勢判斷

### 4.1 轉折點（頭與底）

以**收盤價觸碰 MA5** 作為確認轉折點的時機，頭與底都以**收盤價**計算：

1. 均線以完整歷史資料計算，不限於計算區間，因此歷史足夠時，計算區間的第一根 K 棒就有 MA5。以計算區間內第一根有 MA5 的 K 棒決定初始狀態：收盤 > MA5 為「上方」，否則為「下方」。這根 K 棒只用來決定狀態，從下一根開始判斷觸碰。
2. 狀態為「上方」時，若某日收盤 ≤ MA5（觸碰或跌破），就確認一個**頭**：從上一個轉折點的隔天往後到當天（含），收盤價最高的那根 K 棒。之後狀態轉為「下方」。
3. 狀態為「下方」時，若某日收盤 ≥ MA5（觸碰或站上），就確認一個**底**：同樣的區間內，收盤價最低的那根 K 棒。之後狀態轉為「上方」。
4. 第一個轉折點的區間從計算區間的起點開始。
5. 區間內有多根同為極值時，取日期較晚的一根。
6. 頭與底必然交替出現。最後一次觸碰之後的走勢尚未確認，不產生轉折點。
7. 不做波段雜訊過濾。
8. 計算區間包含今日，也就是以收盤後的觀點判斷：今日收盤觸碰 MA5 就確認轉折點。盤中以暫定 K 棒的現價判斷，等於假設現價就是收盤價，收盤前可能改變（D22）。

| 參數 | 說明 | 預設 |
|---|---|---|
| `pivot_ma` | 判斷觸碰用的均線 | 5 |
| `lookback_days` | 計算轉折點使用的 K 棒數：截至今日（含）的最近 n 根，即「計算區間」 | 120 |

### 4.2 趨勢分類

**步驟一：基本趨勢**。使用**截至今日已確認**的轉折點判斷（含今日確認的轉折點；盤中為暫定 K 棒，見 4.1 第 8 點）：

| 趨勢 | 條件 |
|---|---|
| 多頭 `bull` | 最近兩個頭後 > 前，**且**最近兩個底後 > 前 |
| 空頭 `bear` | 最近兩個頭後 < 前，**且**最近兩個底後 < 前 |
| 盤整 `range` | 其他情況（含相等） |
| 資料不足 `unknown` | 已確認的頭或底少於 2 個 |

**步驟二：破位修正**。檢查最近一個已確認轉折點之後到今日（含今日現價）的收盤價；最近一個轉折點就是今日時，沒有收盤價可檢查，維持基本趨勢：

- 基本趨勢為多頭，且其中最低收盤 < 最近一個已確認的底 → 改判為**盤整**。理由：跌破前底後會形成頭頭高、底底低，屬於盤整。
- 基本趨勢為空頭，且其中最高收盤 > 最近一個已確認的頭 → 改判為**盤整**。理由同上：突破前頭後會形成頭頭高、底底低。

「資料不足」不等於盤整，不參與任何有趨勢條件的規則。

趨勢只由轉折點（4.1）與破位修正決定，不因其他 K 線條件（例：跌破月線）或規則是否觸發而改變（D24）。例：盤整股出現長紅爆量過前高會觸發 E2，但趨勢仍為盤整，直到新的轉折點改變判斷。

---

## 5. 選股規則

### 5.1 判斷流程

```
觀察清單中的每檔股票
  → 建立 StockContext（歷史 K + 今日暫定 K、均線、轉折點、趨勢）
  → 多方、空方各自判斷：
      前置條件：該方向的全部通過才繼續
      逐一評估該方向的觸發規則：各規則獨立，可同時觸發多條
  → 至少一條觸發 → 列入該方向的結果，並標示觸發了哪些規則
  → 符合進場規則（5.5）時，再標示「符合進場」
```

每條規則屬於多方或空方（由規則本身決定，D26）。多方前置條件要求在月線之上、空方要求在月線之下，因此同一檔股票同一天只會出現在其中一邊。

規則需要的數值因歷史不足而算不出來時（例：不到 20 根沒有 MA20、不到 40 根沒有完整的前高），該條件視為不成立：前置條件不通過、規則不觸發（D23）。

### 5.2 前置條件（Filters）

| ID | 方向 | 名稱 | 條件 |
|---|---|---|---|
| `above_ma20` | 多方 | 站上月線 | 現價 > 今日 MA20。未通過者不評估任何多方觸發規則。 |
| `below_ma20` | 空方 | 跌破月線 | 現價 < 今日 MA20。未通過者不評估任何空方觸發規則；在月線之上，或剛好等於月線時，空方規則都不評估。 |

### 5.3 觸發規則（Trigger Rules）

觸發規則篩出值得看的候選，不等於實際進場（5.5）。

每條規則都有 `trends` 參數，列出適用的趨勢，可在設定檔調整。空陣列代表不限，此時「資料不足」`unknown` 的股票也會評估。

多方：E1–E3。空方：E4–E6，E4、E5 與 E1、E3 對稱（D26），E6 與 E2 對稱但不看成交量（D27）。

**E1 `bull_ma5_breakout`：多頭突破五日線紅 K**

- 趨勢：多頭（經 4.2 破位修正後）
- 突破 MA5（昨收 ≤ 昨日 MA5，現價 > 今日 MA5）
- 今日為紅 K

> 備註：回測時若跌破前底，尚未站回時由 4.2 的破位修正改判為盤整；站回五日線時確認的新底低於前底，趨勢同樣為盤整。兩種情況 E1 都不會觸發，因此「多頭回測不破低後站回」的情境已涵蓋在 E1 中。

**E2 `range_breakout_volume`：盤整長紅爆量過前高**

- 趨勢：盤整（經 4.2 破位修正後）
- 今日為長紅
- 爆量：今日量 ≥ 昨日量 × `volume_ratio`（盤中用預估全日量，第 6 節、D63）
- 現價 > 前高（不含今日，最近 `high_lookback_days` 日的最高價）

**E3 `ma_bull_alignment`：三線多排**

- 趨勢：不限
- 今日 MA5 > MA10 > MA20，且昨日尚未多排：只在形成當天觸發，避免多排期間每天重複出現（`only_on_formation: true`）。
- 只看均線排列，不要求紅 K 或上漲（D25）：下跌當天若均線剛好形成多排，同樣觸發。

**E4 `bear_ma5_breakdown`：空頭跌破五日線黑 K**（空方，與 E1 對稱）

- 趨勢：空頭（經 4.2 破位修正後）
- 跌破 MA5（昨收 ≥ 昨日 MA5，現價 < 今日 MA5）
- 今日為黑 K

> 備註：反彈時若突破前頭，尚未跌回時由 4.2 的破位修正改判為盤整；跌回五日線時確認的新頭高於前頭，趨勢同樣為盤整。兩種情況 E4 都不會觸發。

**E5 `ma_bear_alignment`：三線空排**（空方，與 E3 對稱）

- 趨勢：不限
- 今日 MA5 < MA10 < MA20，且昨日尚未空排：只在形成當天觸發（`only_on_formation: true`）。
- 只看均線排列，不要求黑 K 或下跌。

**E6 `range_breakdown`：盤整長黑破前低**（空方，與 E2 對稱但不看成交量）

- 趨勢：盤整（經 4.2 破位修正後）
- 今日為長黑：(開盤 − 現價) / 昨收 ≥ `min_body_pct`
- 現價 < 前低（不含今日，最近 `low_lookback_days` 日的最低價）
- 不看成交量（D27）

### 5.4 出場規則（已定義，用於交易回測）

多方部位只看收盤，下列條件先成立的當天以收盤價賣出（D51）：

| 條件 | 定義 | 參數 |
|---|---|---|
| 跌破五日線 | 現價 < 今日 MA5；剛好等於 MA5 時不賣。判斷用未還原價（D8） | `below_ma_exit`：`ma` 5 |
| 到期 | 進場後第 5 個交易日（進場當天不算） | `max_hold_exit`：`days` 5 |

- 不設固定百分比的停損與停利（比較結果見 `RESEARCH_PLAN.md` 第 8 節）。
- 只看收盤，所以沒有「同一天同時碰到停損與停利」的問題；代價是盤中跌再深也要等到收盤，實際虧損可能比預期大。
- 收盤跌停鎖死賣不掉時，順延到之後第一個沒有收在跌停價的收盤，可以超過 5 天。跌停價的算法同 14.1。
- 設定在 `rules.yaml` 的 `exit_rules`，任一條成立就賣出，原因取 `rules.yaml` 順序的第一條。只有交易回測（`RESEARCH_PLAN.md` 4.2）使用；每日的 `scan`、`update` 不使用，也不推播出場提醒（系統不知道實際持股）。出場規則不列入規則檔指紋（D56）。

### 5.5 進場規則（已定義，用於推播標示與交易回測）

觸發規則（5.3）只篩出值得看的候選，不等於實際進場：一天可能有數十檔觸發，不可能全部進場，收在漲跌停的訊號也很難成交。分成三層定義：觸發（候選）、進場（實際要做哪些、怎麼做）、出場（5.4）。

**多方**：下列條件全部成立的當天，以收盤價買進（D50）：

| 條件 | 定義 |
|---|---|
| 趨勢 | 多頭（經 4.2 破位修正後） |
| E1 | 當天觸發 E1：通過 `above_ma20`、突破 MA5、紅 K（5.3） |
| 過昨高 | 現價 > 昨日最高價 |
| 五日線上揚 | 今日 MA5 > 昨日 MA5 |

- 不包含已在五日線上方的續漲：E1 要求昨收 ≤ 昨日 MA5。
- 只有這一條。其他觸發規則單獨成立時不進場；盤整趨勢先不做，因為盤整突破的股票通常在尾盤前已漲停，買不到。
- 時點與價格：實際以 13:10 的暫定 K 棒判斷、在收盤買進；回測以收盤 K 棒判斷、以當日收盤為進場價。
- 成交限制：收在漲停價視為不成交（判斷方式同 14.1）。持有中不重複進場。
- 推播（D54）：符合的股票在訊息中標示「✅ 符合進場」（第 11 節），其他內容不變，也不影響觸發規則與趨勢。現價已等於漲停價時不標示：盤中以 MIS 參考價計算漲停價；回放沒有 MIS 參考價，改用前一日收盤，除權息日可能與實際不同（2021 年以來符合條件的 5,649 筆中有 5 筆）。設定在 `rules.yaml` 的 `entry_rules`，不列入規則檔指紋；標示不寫入訊號紀錄，要統計時以規則重算。系統不知道實際持股，所以「持有中不重複進場」只用於統計，推播不判斷。
- 尚未定義：如何挑選與同時最多幾檔、部位大小與資金上限。歷史上可成交的訊號平均每天 3.4 檔，全部都買時平均同時持有約 11 檔。

**空方**：先不做（D55）。E4–E6 照常推播當作觀察，不標示符合進場。多方規則的反向版本（空頭、E4、現價 < 昨日最低價、MA5 下彎，收盤站上 MA5 或第 5 個交易日回補）測過沒有優勢，尾端風險比多方大（`RESEARCH_PLAN.md` 第 8 節）。要做空之前，先取得融券與券源資料，並定好連續漲停時的風險上限。
訊號回測（14.1）與訊號成績單（`RESEARCH_PLAN.md` 4.1）的「進場價」只是統計用的假設：假設每個訊號都進場，M6 用當日收盤，成績單用 13:10 現價，與這裡的進場規則無關。

---

## 6. 盤中暫定 K 棒

13:10 時今日 K 棒尚未完成。以 MIS 快照合成「今日暫定 K 棒」，附加在歷史 K 棒的最後一根：

| 欄位 | 來源 |
|---|---|
| open / high / low | MIS 開盤、最高、最低 |
| close | MIS 最新成交價：`z`，為 `-` 時用最後一筆成交 `trade.z`（D47）；兩者都沒有時依 8.2 處理 |
| volume | MIS 累積成交量（張） |

注意事項：

- 紅 K、長紅、突破均線等判斷都是「截至 13:10」的狀態，收盤前可能改變。Discord 訊息必須標示為盤中暫定結果。
- 13:10 的成交量只是全天的一部分（尚未包含 13:25–13:30 的收盤集合競價）。爆量改用**預估全日量**（D63、14.4）：13:10 的累積量 ÷ 13:10 累積量占全天量的比例，比例依前 20 個交易日的平均成交值分三組（86%～89%，M13 的研究），設定在 `rules.yaml` 的 `volume_estimate`。原本直接與昨日全日量比較，能過門檻代表量確實很大，但收盤後爆量的股票只抓到約 73%；預估後約 91%，代價是判斷爆量的股票中約 3.4% 收盤後並未爆量。掃描時間離 13:10 超過 10 分鐘時不預估，照原本直接比較。此外資料庫的昨日量含零股、盤後定價、鉅額交易，MIS 只含一般交易，使判斷偏保守（D21）。
- 轉折點與趨勢都納入今日暫定 K 棒（D22）：盤中觸碰 MA5 會即時確認轉折點，盤中跌破前底的多頭股也會即時改判為盤整。這些都可能在收盤前改變。
- 規則中的「昨收」一律取 K 棒資料的前一根收盤（第 3 節），不使用 MIS 的 `y`。MIS `y` 只用於顯示漲跌幅（第 11 節）與一致性檢查（7.2）。
- 今日尚無成交或無法取得價格的股票不合成暫定 K 棒，見 8.2。

---

## 7. 系統架構

```mermaid
flowchart LR
    subgraph after["盤後 job：daily_update"]
        F[FinMind API] --> U[抓取並轉換日 K] --> DB[(SQLite)]
    end
    subgraph intraday["盤中 job：intraday_scan（13:10）"]
        M[TWSE MIS] --> T[合成暫定 K 棒]
        DB --> C[建立 StockContext]
        T --> C --> R[規則引擎] --> D[Discord webhook]
    end
    W[watchlist.yaml] --> U
    W --> M
    RC[rules.yaml] --> R
```

兩支程式透過資料庫連接：**盤中掃描依賴盤後 job 寫入的歷史日 K**（均線與轉折點都需要歷史資料）。

### 7.1 盤後 job（`daily_update`）

1. 讀取觀察清單。
2. 對每檔股票查詢資料庫的最後日期，向 FinMind 補抓隔天到今天的日 K。資料庫沒有該檔資料（新加入清單）時，回補 `backfill_days` 個日曆天。已是最新的股票不送出請求。
3. 統一單位（成交量存「張」）後寫入 `daily_prices`；同一檔同一天已存在時覆寫。每檔抓完立即寫入。
4. 任何一檔請求失敗（重試 `finmind.retry` 次後仍失敗、超過請求上限、token 錯誤等）就中止，結束碼為 1。已寫入的資料保留，重新執行會從中斷處繼續。
5. FinMind 公告的更新時間為週一至五 17:30，排程預設 21:00（第 14 節）。成功時不推播 Discord；失敗時推送錯誤通知（D30），否則要到隔天掃描出現大量「昨收不一致」才會發現。
6. 個股之後更新加權、櫃買指數的日 K，寫入 `index_prices`（14.3、D60）：資料庫沒有時回補 `backfill_days`，之後只補最後一筆的隔天到今天，`--since` 不適用；每天多 2 次請求。失敗時同第 4 步，個股已經寫入。

### 7.2 盤中 job（`intraday_scan`）

1. 依 `mis.batch_size` 分批向 MIS 查詢觀察清單中的所有股票（8.2）。
2. **交易日檢查**：MIS 回傳的資料日期全部都不是今天 → 判定為非交易日，直接結束（結束碼 0），不推播。個別股票的資料日期不是今天時，該檔視為無報價、不評估。
3. 拿不到成交價（`z` 與 `trade.z` 都是 `-`）的股票等待 `missing_price_wait_sec` 秒後重新查詢，最多 `missing_price_retry` 次；仍沒有時改用替代價（8.2）。重新查詢失敗（重試 `retry` 次後仍失敗）時不中止，記錄警告並沿用第一次的報價，同樣改用替代價（D40）。
4. **資料一致性檢查**：比對 MIS 昨收 `y` 與資料庫中今天以前最後一筆收盤價（資料庫沒有該檔日 K 時也算不一致）。不一致時，在訊息底部彙總警告並列出代號，例：「昨收不一致（除權息或資料未更新）：2330、XXXX」。除權息日的參考價本來就會不同，因此文字同時列出兩種可能。不一致的股票規則照常評估。
   - 已知限制：若資料庫確實未更新，K 棒中的「昨日」會是前一個有資料的交易日，與昨日比較的判斷（突破、爆量、多排形成）會錯位。目前只警告、不中止。
5. 合成暫定 K 棒（無成交或無報價者略過，見 8.2），接在資料庫中今天以前的日 K 之後（資料庫已有今天的日 K 時以暫定 K 棒取代）→ 建立 StockContext（爆量用的預估比例：依前 20 個交易日的平均成交值把觀察清單分組，第 6 節、14.4）→ 執行規則引擎。
6. 依族群分組推送 Discord。推送前讀取研究端產生的營收年增快照（D57、D58），只用於顯示；讀不到、格式錯誤或過期時不顯示，訊息底部提醒，掃描照常（第 11 節）。推送前另查加權、櫃買指數（一個 MIS 請求），以 `index_prices` 的日 K 加上暫定 K 棒計算趨勢、月線與三線排列，顯示在標題下方；同樣只用於顯示，拿不到時底部提醒，掃描照常（14.3、D60）。
7. **推播成功後寫入訊號紀錄**（M7，D45、D46）：執行紀錄、推播的每個訊號、MIS 回傳的全部報價（重新查詢的以新的取代）、推播中顯示的指數與它的趨勢（`index_snapshots`，14.3）寫入 `screener.db`（8.3），原始資料列另存 `snapshot_dir` 下的壓縮檔（檔名為掃描時間，例 `2026-11-04_131005.json.gz`）。先寫壓縮檔，再在同一個交易內寫入資料庫，任何一步失敗時資料庫不會留下不完整的紀錄。`--dry-run`、`--replay`、非交易日與推播失敗時不寫入。寫入失敗時推送錯誤通知（「已推播 Discord，但訊號紀錄寫入失敗」），結束碼 1；已推播的訊息不受影響。
8. 每個請求失敗時重試 `retry` 次；仍失敗就推送錯誤通知到 Discord，避免使用者誤以為只是沒有訊號（第 3 步的重新查詢除外）。MIS 沒有回傳任何觀察清單股票的報價，或交易日卻沒有任何一檔可評估時，同樣視為失敗。
   - 錯誤通知的格式：「❌ 盤中選股執行失敗（2026-11-02 13:10）」、錯誤原因、log 檔路徑。資料庫不存在、`watchlist.yaml` 或 `rules.yaml` 錯誤（結束碼 2）、程式例外也會通知；`update` 相同（D62）。
   - 不通知的情況：`--dry-run`；`settings.yaml` 本身無法載入（此時連 log 與 Discord 的設定都讀不到，錯誤只印在終端，結束碼 2，D62）；推送錯誤通知本身失敗（只記錄在 log）。

---

## 8. 資料來源與資料庫

### 8.1 FinMind（盤後）

- 資料集：台股日成交資訊 `TaiwanStockPrice`。`GET https://api.finmindtrade.com/api/v4/data`，參數 `dataset`、`data_id`、`start_date`、`end_date`。
- Token 放在 `.env`（`FINMIND_TOKEN`），以 `Authorization: Bearer` header 傳送。未設定時以未登入身分查詢（上限較低），並在 log 警告。
- 已實測確認（2026-10-31）：
  - 欄位：`date`、`stock_id`、`open`、`max`、`min`、`close`、`Trading_Volume` 等；`max`／`min` 為最高／最低價。
  - `Trading_Volume` 單位為「股」，數值與證交所「個股日成交資訊」相同，**含一般、零股、盤後定價、鉅額交易**，所以不是 1000 的倍數。寫入時 ÷1000 並四捨五入成「張」。與盤中 MIS 成交量的口徑不同，處理方式見 D21。
  - 沒有整股成交的日子通常沒有資料列，但也可能是一筆**價格全為 0** 的資料列（停牌，或只有零股成交，例：6708 2025-11-07 只成交 21 股）。這種資料列略過不寫入，與沒有資料列一樣視為當天沒有交易；其他價格不是正數的資料列也略過，並記錄警告。
  - 查無資料（代號錯誤、區間內沒有交易）時回傳空陣列，不是錯誤。
  - 部分股票含掛牌前的興櫃交易（D38）。興櫃期間的資料有兩種異常，照原值寫入：`open` 不在 `min`～`max` 範圍內（2026-11-01 檢查 2020-06 起的資料：30 檔、3,793 筆，例：6831、7711、7769 的 2025-11），以及成交不到 500 股而四捨五入成 0 張（93 筆）。兩者**全部在上市日／上櫃日之前**，掛牌後沒有。規則對歷史 K 棒只用到收盤、最高價、最低價與成交量，錯誤的開盤價只有回放到這幾天時才會用到；昨日 0 張時爆量不成立（D39）。以 2026-10-30 為今日，沒有任何股票的計算區間含興櫃 K 棒（6125 廣運 2026-06-01 轉上市，計算區間內轉市前的 17 根是上櫃交易，屬正常資料），新加入剛掛牌的股票時才會受影響。
  - 免費會員每小時 600 次請求（`user_info` 端點的 `api_request_limit_hour`），超過時回 HTTP 402。每檔一次請求，觀察清單 290 檔首次回補約 290 次。
  - 不帶 `data_id` 的全市場查詢需要贊助會員，免費會員只能逐檔查詢。
  - token 錯誤回 HTTP 400（`Token is illegal.`）。
  - 官方文件標示的更新時間：週一至五 17:30（實際以 API 為準）。
  - 大盤指數（2026-11-21 實測）：同一個資料集，`data_id` 為 `TAIEX`（加權）、`TPEx`（櫃買），免費會員可用；欄位同個股，成交量以股計、與個股口徑不同，不使用。11/20 的開高低收與 MIS 相同（14.3）。另有 `TaiwanStockTotalReturnIndex`（兩個市場的報酬指數），目前不使用。
- 請求間隔、逾時、重試次數與退避秒數由 `settings.yaml` 的 `finmind` 區塊設定（9.3）。連線失敗、逾時、HTTP 5xx 才重試；402 與其他 4xx 直接失敗。

### 8.2 TWSE MIS（盤中）

- 非官方公開端點，可能變動：
  `https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch=tse_2330.tw|otc_6488.tw&json=1&delay=0`
- 上市股票用 `tse_` 前綴，上櫃股票用 `otc_` 前綴。一次請求可串接多檔（以 `|` 分隔），依 `batch_size` 分批查詢。
- 已實測確認（2026-10-31，週六；非交易日回傳最後一個交易日 10/30 收盤後的資料）：
  - 欄位：`c` 代號、`n` 名稱、`d` 日期（`20261030`）、`t` 最新成交時間、`z` 最新成交價、`o` 開、`h` 高、`l` 低、`y` 參考價（昨收）、`v` 累積成交量（張）、`b`／`a` 最佳五檔買／賣價（以 `_` 分隔）、`u`／`w` 漲停／跌停價、`trade` 最後一筆成交（`z` 價格、`t` 時間、`v` 張數）。價格為 `"2370.0000"` 形式的字串，沒有值時為 `-`。
  - 觀察清單 290 檔全部查得到；10/30 收盤後的 `o`／`h`／`l`／`z` 與資料庫 10/30 日 K 完全相同，`y` 與 10/29 收盤完全相同。
  - `v` 只含一般交易：10/30 收盤時為資料庫（FinMind）日成交量的 56%～99.7%，中位數 97.5%（D21）。
  - 一次 150 檔可以；290 檔時網址過長，回 HTTP 414，此時錯誤訊息提示調小 `batch_size`。
  - 代號或市場前綴錯誤時，該檔回傳 `c` 為空字串的資料，無法對應：在 log 警告（提示檢查 `market`），並視為無報價。
  - 跌停鎖死時 `b` 為 `-`（沒有買單）；漲停鎖死時 `a` 為 `-`（沒有賣單）。此時另一邊的掛單，收盤後的第一檔就是跌停價／漲停價。盤中則不同（2026-11-03～06 的 13:10 實測）：第一檔的價格是 `0.0000`，第二檔才是實際價格，例：1303 的 `a` 為 `0.0000_271.0000_271.5000_…`。賣價 84 檔次，其中 83 次第二檔為跌停價（例外：4919 最後成交 107.5 為跌停價，第二檔為 108）；買價 10 檔次，第二檔都是漲停價。因此買賣價取第一個有價格的檔位（D48）。
  - 參考價 `y` 已取到升降單位，除權息日可能與官方公告的參考價差一檔（3289 宜特 2026-11-05：MIS 125.5，官方 125.4）。
  - 回應另有 `pz` 等未使用的欄位。10/30 收盤後 `trade.z` 與 `z` 全部相同。`-v` 執行時，拿不到成交價的股票會在 log 記錄完整資料。
- 開盤價 `o` 為 `-` 代表今日尚無成交（含暫停交易）：該檔不評估，在訊息底部彙總「N 檔今日無成交或無報價，未評估」並列出代號。
- 盤中實測（2026-11-02 13:10）：`z` 是最近一次更新（約每 5 秒一次）的成交價，那次更新只有掛單變動、沒有成交時為 `-`：290 檔中 265 檔，等 5 秒重新查詢後仍有 255 檔。最後一筆成交記在 `trade`（例：台積電 `z` 為 `-`，`trade.z` 為 13:10:15 成交的 2340，最佳買價 2335），`pz` 同樣為 `-`。因此現價依序取 `z`、`trade.z`（D47），`trade.z` 是實際成交價，不標註替代值。
- `z` 與 `trade.z` 都沒有值時：先等待數秒後重新查詢（7.2 第 3 步）；仍沒有，或重新查詢失敗（D40），就依序改用最佳買價、最佳賣價（第一個有價格的檔位，D48），並在結果中標註「價格為替代值」與替代來源（D28）。賣價是為了跌停鎖死時沒有買單的情況，此時賣價通常即跌停價，與漲停鎖死時買價即漲停價對稱。買賣價都沒有值時，同樣不評估，併入上一點的彙總。
- 大盤指數（2026-11-21 實測）：`tse_t00.tw`（加權）、`otc_o00.tw`（櫃買）可以一次查詢；回應有 `o`、`h`、`l`、現值 `z`、昨收 `y`，沒有 `v`、`b`、`a`，所以另外解析。與個股分開查詢，失敗不影響個股（14.3）。
- 控制請求頻率（`request_interval_sec`），避免 IP 被暫時封鎖。
- 頻率限制（2026-11-02 實測）：290 檔分 6 批、每批間隔 3 秒，加上 5 秒後重新查詢 6 批，沒有遇到限制。

### 8.3 資料庫（SQLite）

觀察清單與族群以 `config/watchlist.yaml` 為唯一來源，資料庫只存價格：

```sql
CREATE TABLE daily_prices (
    code    TEXT    NOT NULL,
    date    TEXT    NOT NULL,   -- YYYY-MM-DD
    open    REAL    NOT NULL,
    high    REAL    NOT NULL,
    low     REAL    NOT NULL,
    close   REAL    NOT NULL,
    volume  INTEGER NOT NULL,   -- 單位：張
    PRIMARY KEY (code, date)
);
```

- 使用**未還原**價格，與 MIS 即時報價一致。除權息、減資、面額變更會造成價格跳空，可能影響均線與轉折點，屬已知限制（實例：6669 緯穎 2026-09-02 除權 7800 → 2610，隔天因均線仍含除權前價格而觸發三線空排；回測中的處理見 D34）。
- M6 新增除權息與公司行動兩個資料表，只存原始事件，還原價在讀取時計算（14.2）。
- M7 新增盤中掃描的紀錄（7.2 第 7 步；`RESEARCH_PLAN.md` 4.1），只由 `scan` 寫入，研究的 `signal-report` 只讀取：

  ```sql
  CREATE TABLE scan_runs (            -- 實際推播的盤中掃描，每次一筆（D45）
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      date TEXT NOT NULL,             -- 交易日
      scanned_at TEXT NOT NULL,       -- 掃描開始的時間（本機），即訊息標題的時間
      rules_fingerprint TEXT NOT NULL,  -- rules.yaml 解析後內容的 sha256 前 12 碼（只改註解不會變）
      observed INTEGER NOT NULL, evaluated INTEGER NOT NULL, not_evaluated INTEGER NOT NULL,
      substituted INTEGER NOT NULL,   -- 現價為替代值的檔數
      prev_close_mismatch INTEGER NOT NULL,
      raw_file TEXT                   -- MIS 原始資料的壓縮檔（D46）
  );
  CREATE TABLE signals (              -- 推播的訊號：一檔股票觸發的一條規則
      run_id INTEGER NOT NULL, code TEXT NOT NULL, rule_id TEXT NOT NULL, rule_name TEXT NOT NULL,
      side TEXT NOT NULL, trend TEXT NOT NULL,
      price REAL NOT NULL,            -- 推播時的現價
      price_substitute TEXT,          -- best_bid | best_ask；NULL 為成交價
      change_pct REAL, detail TEXT NOT NULL,
      PRIMARY KEY (run_id, code, rule_id)
  );
  CREATE TABLE quote_snapshots (      -- 該次掃描 MIS 回傳的全部股票，欄位同 Quote（10.1）；沒有值時為 NULL
      run_id INTEGER NOT NULL, code TEXT NOT NULL, date TEXT NOT NULL,
      open REAL, high REAL, low REAL, last REAL, prev_close REAL, volume INTEGER, best_bid REAL, best_ask REAL,
      PRIMARY KEY (run_id, code)
  );
  ```

  原始資料列（每檔約 45 個欄位，含五檔價量、漲跌停價）不進資料庫，另存壓縮檔：2026-11-02 實測 290 檔約 45 KB。
- 大盤指數（14.3、D60）另有兩個資料表：`index_prices`（指數的日 K，`update` 寫入）與 `index_snapshots`（推播時的指數報價與趨勢，`scan` 與訊號紀錄在同一個交易內寫入），欄位見 14.3。不放進 `daily_prices` 與 `quote_snapshots`：`rt-backfill`、`rt-check` 讀取 `daily_prices` 的全部代號，成績單的基準是 `quote_snapshots` 的全部代號。指數的 MIS 原始資料列存在同一個壓縮檔的 `index_records`。
- 資料存取透過介面隔離（`data/base.py` 的 `PriceStore`、`ScanStore`、`DailyPriceSource`），未來換資料庫或資料源時只改單一模組。

---

## 9. 設定檔

### 9.1 `config/watchlist.yaml`

每檔股票以產業鏈位置 `industry` 分類：公司「做什麼」，樹狀為族群 › 子分類，每檔恰好一個，以主要營收來源決定（例：銅箔基板廠 → `PCB/CCL`）。原本另有題材 `themes`（市場「炒什麼」），已移除（D31）。

判斷 `industry` 的方法：

- 依 MoneyDJ「營收比重」取主要營收來源；同類產品合併計算（例：國巨的鉭質電容＋MLCC 合計為電容器）。
- 因題材才被列入概念股清單的公司，仍依主要營收歸到它實際所屬的產業（例：大立光因 CPO 題材列入，歸「光學」）。
- 營收項目名稱看不出產品用途時，維持原分類。
- 使用者另有指定時以指定為準（例：台玻歸「PCB/玻璃纖維、玻纖布」）。

```yaml
# 觀察清單（唯一來源）。market: tse = 上市, otc = 上櫃

industries:                  # 族群 → 子分類，子分類依上游到下游排列（決定顯示順序）
  PCB: [銅箔, 玻纖布, CCL, 硬板, HDI, 載板]
  半導體: [晶圓代工, 封測]

stocks:
  - code: "2330"
    name: 台積電
    market: tse
    industry: 半導體/晶圓代工
  - code: "XXXX"             # 範例
    name: 範例CCL廠
    market: otc
    industry: PCB/CCL        # 格式：族群/子分類；族群未列子分類時可只寫族群
```

載入設定時必須驗證：每檔的 `industry` 存在於 `industries`，不符就報錯，避免打錯字造成分類遺漏。族群有列子分類時，`industry` 必須寫到子分類；只寫族群就報錯。

### 9.2 `config/rules.yaml`

```yaml
trend:
  pivot_ma: 5
  lookback_days: 120
  bull_break_to_range: true    # 多頭跌破前底 → 盤整
  bear_break_to_range: true    # 空頭突破前頭 → 盤整

volume_estimate:               # 盤中預估全日量（第 6 節、D63）：只用於 13:10 的爆量；回放與回測不使用
  at: "13:10"                  # 比例對應的時間
  max_gap_minutes: 10          # 掃描時間離 at 超過幾分鐘就不預估
  turnover_days: 20            # 分組用的平均成交值（收盤 × 量）天數，不含今天
  ratios_pct: [88.6, 87.6, 86.4]   # at 的累積量占全天量的比例（%），成交值由小到大分組（RESEARCH_PLAN.md 第 8 節）

filters:                       # 每條規則屬於多方或空方；前置條件只管同方向的觸發規則
  - id: above_ma20             # 多方
    enabled: true
    params: { ma: 20 }
  - id: below_ma20             # 空方
    enabled: true
    params: { ma: 20 }

trigger_rules:                 # trends: bull | range | bear；空陣列 = 不限
  # 多方
  - id: bull_ma5_breakout
    enabled: true
    params: { trends: [bull], ma: 5 }
  - id: range_breakout_volume
    enabled: true
    params: { trends: [range], min_body_pct: 3.0, volume_ratio: 1.3, high_lookback_days: 40 }
  - id: ma_bull_alignment
    enabled: true
    params: { trends: [], mas: [5, 10, 20], only_on_formation: true }
  # 空方
  - id: bear_ma5_breakdown
    enabled: true
    params: { trends: [bear], ma: 5 }
  - id: range_breakdown        # 與 range_breakout_volume 對稱，但不看成交量
    enabled: true
    params: { trends: [range], min_body_pct: 3.0, low_lookback_days: 40 }
  - id: ma_bear_alignment
    enabled: true
    params: { trends: [], mas: [5, 10, 20], only_on_formation: true }

entry_rules:                   # 進場規則（5.5）：只在推播標示「符合進場」，不影響觸發規則與趨勢
  - id: bull_ma5_entry         # 多方：E1 當天，現價 > 昨高，MA5 上揚
    enabled: true
    params: { ma: 5 }

exit_rules:                    # 出場規則（5.4）：只用於交易回測，每日推播不使用；任一條成立就在收盤賣出
  - id: below_ma_exit          # 收盤跌破 MA5
    enabled: true
    params: { ma: 5 }
  - id: max_hold_exit          # 進場後第 5 個交易日
    enabled: true
    params: { days: 5 }
```

### 9.3 `config/settings.yaml`

```yaml
db_path: data/screener.db
log_dir: logs
snapshot_dir: data/snapshots # 盤中掃描推播後保存的 MIS 原始資料（7.2 第 7 步，D46）
backfill_days: 365           # 新加入的股票回補的日曆天數
finmind:
  timeout_sec: 30
  retry: 3                   # 連線失敗、逾時、伺服器錯誤時重試
  retry_backoff_sec: 5       # 第 n 次重試前等待 n × 此秒數
  request_interval_sec: 1    # 兩次請求的最短間隔
mis:                         # timeout_sec、retry、retry_backoff_sec、request_interval_sec 同 finmind
  timeout_sec: 10
  retry: 3
  retry_backoff_sec: 3
  request_interval_sec: 3
  batch_size: 50             # 每次請求的股票數；實測 150 檔可以，290 檔回 HTTP 414
  missing_price_retry: 1     # 成交價為 "-" 時重新查詢的次數
  missing_price_wait_sec: 5  # 重新查詢前等待的秒數
discord:                     # 欄位同 finmind；被限流（HTTP 429）時改等 Discord 指定的秒數
  timeout_sec: 10
  retry: 3
  retry_backoff_sec: 5
  request_interval_sec: 1    # 多則訊息之間的間隔
factor_snapshot:             # 營收年增的快照（D57）：研究指令 factor-snapshot 寫入，scan 唯讀
  path: data/factor_snapshot.csv
  max_age_days: 10           # 產生日到今天超過這麼多天就不顯示，並在訊息底部提醒
market_index:                # 推播與成績單顯示的大盤指數（14.3、D60）；趨勢沿用 rules.yaml 的 trend
  ma: 20                     # 月線
  alignment_mas: [5, 10, 20] # 三線排列，由短到長
```

`market_index` 放在這裡、不放 `rules.yaml`：指數只用於顯示，放進 `rules.yaml` 會改變規則檔指紋，成績單會誤判規則有變更（D60）。

`factor_snapshot` 是每日系統讀取研究產物的唯一例外（D57）：路徑放在這裡，研究端寫入、`scan` 讀取用的是同一個設定。

連線失敗、逾時、回應傳到一半連線中斷與 HTTP 5xx 會重試（FinMind、MIS、Discord 與證交所 ISIN 清單相同）。研究的設定不放在這裡（10.4 規則 4）：`backtest.yaml` 只有研究指令會讀取：`backtest`、`trade-backtest`，以及沿用其中驗證段起點與交易成本（`cost`、`trade.min_commission`）的 `factor-report`、`portfolio-backtest`、`portfolio-track`；`portfolio-track` 是每週六的排程，`backtest.yaml` 寫錯時會失敗並通知研究頻道。欄位見 14.1 與 `RESEARCH_PLAN.md` 4.2；`research.yaml` 只有研究指令會讀取（`events`、`signal-report`、`market-update`、`market-check`、`factor-report`、`portfolio-backtest`、`portfolio-track`、`factor-snapshot`，以及 `--universe market` 與有因子挑選的回測），見 9.5。`backtest.yaml` 的 `trade.factor_picks`（交易回測的因子挑選，`RESEARCH_PLAN.md` 4.7）不是空陣列時，`trade-backtest` 也會讀取 `research.yaml` 與 `market.db`。

### 9.4 `.env`（不進版控，另提供 `.env.example`）

```
FINMIND_TOKEN=
DISCORD_WEBHOOK_URL=
DISCORD_RESEARCH_WEBHOOK_URL=      # 研究的定期報告（M7 起，D43）
SHIOAJI_API_KEY=                   # 盤中即時系統（M12 起，REALTIME_PLAN.md 第 3 節）；只有 rt- 指令讀取
SHIOAJI_SECRET_KEY=
```

### 9.5 `config/research.yaml`（研究指令專用）

```yaml
events:                         # events 指令（14.2）
  refetch_days: 7               # 已查過的股票，從上次查詢的迄日往前重疊幾天再查
  reference_tolerance_pct: 0.5  # 交叉驗證：以股利金額計算的參考價與官方差異超過此值（%）時列在 log
  dividend_lookahead_days: 30   # 股利資料的查詢迄日往後放寬的天數（14.2）
isin:                           # 證交所 ISIN 清單（上市日／上櫃日），events 使用；欄位同 settings.yaml 的 finmind
  timeout_sec: 60               # 上市清單約 10 MB
  retry: 3
  retry_backoff_sec: 5
  request_interval_sec: 1
signal_report:                  # 訊號成績單（RESEARCH_PLAN.md 4.1）
  horizons: [1, 5]              # 「累積」一段的持有交易日數
  top_n: 3                      # 本週表現最好、最差各列出幾個
  output_dir: data/research/signal_report     # 明細 CSV
  backtest_summary: data/backtest/summary.csv # 對照「M6 驗證段」；不存在時不顯示
market:                         # 全市場資料（M8，RESEARCH_PLAN.md 4.3）
  db_path: data/market.db       # 每日系統不讀取（10.4）
  raw_dir: data/research/market_raw   # 證交所、櫃買中心的原始回應（壓縮檔）
  start: 2015-01-01             # 回補的起點
  signal_start: 2015-07-01      # --universe market 的訊號起點
  compare_start: 2021-01-01     # 與觀察清單並列的起點
  universe: { size: 500, lookback_days: 60 }  # 每月取前 60 日平均成交金額的前 500 檔
  output_dir: data/backtest/market
  check_dir: data/research/market_check
  exchange: { timeout_sec: 30, retry: 3, retry_backoff_sec: 30, request_interval_sec: 5 }  # 兩邊各自計算間隔
  mops: { timeout_sec: 30, retry: 3, retry_backoff_sec: 30, request_interval_sec: 5 }      # 公開資訊觀測站（M9）
  revenue_available_day: 10     # M 月營收在 M+1 月這一天之後的第一個交易日才能用（RESEARCH_PLAN.md R26）
  revenue_settle_days: 5        # 上一個日子再過幾天視為公布完成
factors:                        # 單因子研究（RESEARCH_PLAN.md 4.4、4.5）：持有天數、分組數、輸出位置與因子清單
  output_dir: data/research/factors
  horizons: [1, 5, 20]
  decay_horizons: [1, 2, 3, 5, 10, 20]
  summary_horizon: 5
  quantiles: 5
  min_stocks: 100
  min_industry_stocks: 5
  definitions: [...]            # id、kind（程式註冊的計算方式）、params
portfolio:                      # 組合回測與模擬組合（M10，RESEARCH_PLAN.md 4.6）
  initial_capital: 300000
  factors: [rev_yoy, rev_accel, bp, dy]   # 候選因子（R30），必須是 factors.definitions 的 id
  top_n: [10, 20]
  picks: [top_factor, top_value]
  liquidity_factor: adv_60      # top_value 排序用的因子
  random_runs: 100
  random_seed: 42
  output_dir: data/research/portfolio
  paper_db_path: data/research/paper_portfolio.db   # 模擬組合的狀態，每日系統不讀取
  track: { factor: dy, top_n: 10, pick: top_value }   # 模擬組合追蹤的一組，必須是回測比較過的組合（R36、R38）
```

FinMind 與 Discord 的請求設定沿用 `settings.yaml`。M7 之前 `isin`、`events` 與 `finmind.dividend_lookahead_days` 放在 `settings.yaml`（D44 修正）。

---

## 10. 擴展性設計

### 10.1 核心型別與規則介面

```python
class Trend(str, Enum):
    BULL = "bull"          # 多頭
    RANGE = "range"        # 盤整
    BEAR = "bear"          # 空頭
    UNKNOWN = "unknown"    # 資料不足

class Side(str, Enum):
    LONG = "long"          # 多方
    SHORT = "short"        # 空方

@dataclass(frozen=True)
class Pivot:
    date: date
    close: float
    kind: Literal["peak", "trough"]    # 頭 / 底

@dataclass(frozen=True)
class Quote:                   # 盤中即時報價（MIS 快照）；沒有值（"-"）的欄位為 None
    code: str
    date: date
    open: float | None         # None：今日尚無成交
    high: float | None
    low: float | None
    last: float | None         # 最新成交價；None：該時點沒有成交
    prev_close: float | None   # 參考價 y
    volume: int | None         # 累積成交量（張）
    best_bid: float | None
    best_ask: float | None
    raw: Mapping[str, Any] | None = field(default=None, compare=False)   # MIS 原始資料列，供存檔（D46）
    def current_price(self) -> tuple[float | None, PriceSubstitute | None]: ...   # 成交價→買價→賣價（D28、D47）

@dataclass
class StockContext:
    info: StockInfo            # code, name, market, industry
    bars: pd.DataFrame         # 歷史日 K；最後一列為今日（盤中為暫定 K 棒）
    is_tentative: bool
    pivots: list[Pivot]        # 截至今日已確認的轉折點（盤中含暫定 K 棒）
    trend: Trend               # 已套用 4.2 破位修正
    volume_estimate_ratio: float | None = None   # 盤中預估全日量的比例（14.4、D63）；None = 今日量直接使用
    def ma(self, n: int) -> pd.Series: ...    # 計算後快取

@dataclass(frozen=True)
class Signal:
    rule_id: str
    rule_name: str
    detail: str                # 例："量比 1.80x，突破 40 日高 123.5"
    side: Side

class Rule(ABC):
    id: ClassVar[str]
    name: ClassVar[str]
    def __init__(self, params: dict[str, Any]) -> None: ...

class FilterRule(Rule):
    side: ClassVar[Side]       # 只管同方向的觸發規則
    @abstractmethod
    def passes(self, ctx: StockContext) -> bool: ...

class TriggerRule(Rule):
    side: ClassVar[Side]
    def applies_to(self, trend: Trend) -> bool: ...   # 依 params["trends"] 判斷
    @abstractmethod
    def evaluate(self, ctx: StockContext) -> Signal | None: ...

class EntryRule(Rule):         # 進場規則（5.5）：判斷當天觸發的候選是否符合進場
    side: ClassVar[Side]
    @abstractmethod
    def matches(self, ctx: StockContext, signals: Sequence[Signal]) -> bool: ...

@dataclass(frozen=True)
class Position:                # 持有中的部位，供出場規則判斷
    code: str
    entry_date: date
    entry_price: float
    held_days: int             # 進場後經過的交易日數，進場當天為 0

class ExitRule(Rule):          # 出場規則（5.4）：只用於交易回測
    side: ClassVar[Side]
    @abstractmethod
    def evaluate(self, ctx: StockContext, position: Position) -> Signal | None: ...
```

規則以裝飾器註冊（例：`@register_rule("bull_ma5_breakout")`）。引擎讀取 `rules.yaml`，依 `id` 從註冊表建立已啟用的規則。

### 10.2 新增一條規則

1. 在 `rules/trigger/` 新增檔案，繼承 `TriggerRule`，並以 `@register_rule("新規則id")` 註冊。以 `side` 指定多方或空方（未指定時無法註冊），以 `params_schema` 宣告參數與型別，需要檢查數值時覆寫 `configure`。`rules/` 下的模組會被自動匯入。
2. 在 `rules.yaml` 的 `trigger_rules` 加入設定。規則 id 不存在、參數缺少、多出或型別不符時，執行時直接報錯。
3. 在 `tests/rules/` 加上對應的測試。

不需要修改引擎、資料層或推播程式。進場、出場規則的做法相同：在 `rules/entry/`、`rules/exit/` 新增、繼承 `EntryRule`、`ExitRule`，並加進 `rules.yaml` 的 `entry_rules`、`exit_rules`。

### 10.3 設計原則

- 指標（均線等）集中在 `analysis/indicators.py` 計算並快取，規則只讀取、不重算。
- 消除浮點誤差（`analysis/numeric.py`）：價格最多兩位小數、成交量為整數，均線與門檻計算（長紅的實體、爆量的倍數）的精確值都只有有限位小數，四捨五入到小數 6 位後再比較，「剛好等於門檻」才會判斷正確；不相等時差距遠大於 1e-6，不會因此變成相等。實測未處理時約三分之一的均線值有誤差，(10.35 − 10.05) / 10 也會算成 2.99999…%。
- 顯示的數字一律四捨五入，尾數 5 進位、負數往遠離 0 的方向（`formatting.py` 的 `round_half_up`，D61）：推播的價格、漲跌幅、相對月線、營收年增，規則明細的均線、前高、前低、實體與量比，以及 `analyze` 的輸出。Python 的 `round` 與格式化字串依二進位的實際值取捨：30.455 存成 30.45499…，會顯示成 30.45；2.125 剛好可以精確表示，卻取偶數變成 2.12。所以先以上一點的方式消除浮點誤差，再用十進位四捨五入。研究與回測的報告、CSV 沿用原本的格式。
- 第 3 節的名詞（紅 K、長紅、爆量、突破、均線上揚、過昨高、前高、均線排列）集中定義在 `rules/conditions.py`，各規則共用。
- 規則是純邏輯：輸入 `StockContext`，輸出 `Signal | None`，不碰網路與資料庫，方便測試。
- 資料來源以介面隔離，換資料源只需修改單一模組。

### 10.4 每日系統與研究功能的邊界

每日的 `scan`、`update` 由工作排程器自動執行，必須保持穩定；研究功能（訊號回測與 M7 起的研究，見 `RESEARCH_PLAN.md`）會經常修改。兩者在同一個專案中，以下列規則隔開（D42）。

| 項目 | 每日系統 | 研究功能 |
|---|---|---|
| 指令 | `update`、`scan`（排程執行）、`analyze` | `events`、`backtest`、`trade-backtest`、`signal-report`（M7）、`market-update`、`market-check`（M8）、`factor-report`（M9）、`portfolio-backtest`、`portfolio-track`（M10）、`factor-snapshot`（M11），以及之後的研究指令 |
| 程式 | `jobs/daily_update.py`、`jobs/intraday_scan.py`、`jobs/analyze.py` | `backtest/`、`research/`（M7 起）、`jobs/` 中研究指令的程式 |
| 資料 | `data/screener.db`：觀察清單與大盤指數的日 K（`update` 寫入）、訊號紀錄與推播時的指數（M7、14.3，`scan` 寫入，8.3）；`data/snapshots/`（MIS 原始資料，`scan` 寫入）；唯讀 `data/factor_snapshot.csv`（D57） | 讀取 `screener.db`；除權息與公司行動由 `events` 寫入 `screener.db`；全市場資料存在 `data/market.db`，輸出在 `data/backtest/`、`data/research/`；`factor-snapshot` 寫入 `data/factor_snapshot.csv`（D57） |
| 設定 | `settings.yaml`、`watchlist.yaml`、`rules.yaml` | `backtest.yaml`、`research.yaml` |
| 套件 | pandas、requests、PyYAML、python-dotenv | 另加研究專用套件（選用依賴群組 `research`：plotly） |
| 排程 | `stock-screener-scan`、`stock-screener-update` | 獨立的工作：`stock-screener-weekly`（M7 成績單，每週六 10:00）、`stock-screener-market`（M8 全市場資料，每週六 09:00）、`stock-screener-portfolio`（M10 模擬組合，每週六 09:30）、`stock-screener-snapshot`（M11 因子快照，每週六 09:45） |
| 文件 | 本文件 | `RESEARCH_PLAN.md` |

兩邊共用的模組：`models.py`、`config.py`、`http.py`、`logging_setup.py`、`formatting.py`、`data/`、`analysis/`、`rules/`、`engine.py`、`notify/`、`jobs/__init__.py`、`__main__.py`。

規則：

1. **依賴只能單向。** 研究程式可以匯入共用模組；每日系統與共用模組不可以匯入研究程式（`screener.backtest`、`screener.research`、研究指令的 job）。CLI 在執行研究指令時才匯入對應的程式（同 M6 的 `backtest`）。以測試確認執行 `update`、`scan` 時不會載入任何研究程式與研究套件。
2. **共用模組的修改，每日系統的測試必須全數通過。** 研究需要的新功能先放在研究程式，確定兩邊都會用到才移到共用模組。
3. **資料分開。** 研究指令不寫入 `screener.db` 的日 K 與訊號紀錄；全市場資料與研究的中間結果存在 `market.db` 與 `data/research/`，每日系統不讀取。唯一的例外是 `data/factor_snapshot.csv`（D57）：研究端每週寫入、`scan` 唯讀的一份小檔案，格式固定，讀寫都在共用的 `data/factor_snapshot.py`；讀不到、格式錯誤或過期時 `scan` 照常推播，只是不顯示營收年增。
4. **設定分開。** 研究專用的設定放在 `backtest.yaml`、`research.yaml`，不放在 `settings.yaml`：`settings.yaml` 每個指令都會載入並驗證，研究的設定寫錯會讓 `scan` 失敗。研究不為了實驗修改 `rules.yaml`，改用 `--rules-file`（D35）。
5. **套件分開。** 研究專用套件放在 `pyproject.toml` 的選用依賴群組 `research`；排程使用的環境不需要安裝也能執行 `update`、`scan`。
6. **推播與排程分開。** 研究的定期報告推播到另一個 Discord 頻道（`.env` 的 `DISCORD_RESEARCH_WEBHOOK_URL`，D43）；研究的推播與排程失敗時都不影響每日的推播與排程；研究的排程避開 13:10 前後與 21:00 起的一小時（`update` 會用掉該小時約一半的 FinMind 額度）。
7. **開發在分支或 worktree 進行。** 主資料夾的 `main` 供排程使用，不直接修改（第 14 節）。
8. **拆分條件。** 研究程式的規模超過每日系統，或需要大型套件（例：機器學習）時，評估把研究功能拆成獨立專案。依賴單向時，拆分只需搬移研究程式與研究設定。

既有不符合上述規則的地方，已在 M7 修正（D44）：

- 規則 4：`settings.yaml` 的 `isin`、`events` 區塊與 `finmind.dividend_lookahead_days` 只有 `events` 使用，但每個指令都會載入驗證。→ 移到 `research.yaml`（9.5）；`settings.yaml` 再出現這兩個區塊時載入報錯（未知的欄位）。
- 規則 5：plotly 列在主要依賴，排程使用的環境也會安裝。→ 移到選用依賴群組 `research`。
- 規則 1：`__main__.py` 一開始就匯入 `jobs/corporate_events.py`（`events`）。→ `events`、`backtest`、`signal-report` 都在執行該指令時才匯入。

依賴方向以測試確認（`tests/test_cli.py`）：另開一個行程執行 `update`、`scan --dry-run`、`scan --replay --dry-run` 後，plotly、`screener.backtest`、`screener.research` 與研究指令的 job 都沒有被載入；`research.yaml` 不存在或寫錯時，`update`、`scan` 照常執行；因子快照不存在、格式錯誤、過期，或讀取時發生意外的錯誤時，`scan` 照常推播（`tests/jobs/test_intraday_scan.py`）。

**盤中即時系統（M12 起，D59）** 是第三個部分，規劃與邊界規則在 `REALTIME_PLAN.md` 4.2，原則與上面相同：

- 每日系統、共用模組與研究程式都不匯入即時系統的程式（`src/screener/realtime/`）。
- 即時系統的設定（`realtime.yaml`、`daytrade.yaml`）、資料（`realtime.db`、`intraday.db`、錄製檔）、套件（選用依賴群組 `realtime`）與排程都分開；可以唯讀 `screener.db` 的日 K，不寫入。
- 13:10 的 `scan` 繼續用 MIS，不依賴 Shioaji。
- 即時系統的指令（M12：`rt-probe`、`rt-record`、`rt-bars`；M13：`rt-backfill`、`rt-check`、`rt-backtest`、`rt-volume`）在執行時才匯入；shioaji 只裝在另一個虛擬環境 `.venv-realtime`，排程用的 `.venv` 不安裝（`REALTIME_PLAN.md` L14）。
- 以測試確認（`tests/test_cli.py`）：另開一個行程執行 `update`、`scan --dry-run`、`scan --replay --dry-run` 後，`shioaji`、`screener.realtime` 與即時系統指令的 job 都沒有被載入；`realtime.yaml`、`daytrade.yaml` 不存在或寫錯時，`update`、`scan` 照常執行。測試中 `import shioaji` 一律失敗（`tests/conftest.py`），不會連到 Shioaji。

---

## 11. Discord 輸出格式

```
【盤中選股】2026-10-30 13:10（暫定 K 棒，收盤前可能變動）
加權 36,033.29 ▼6.23%｜空頭｜月線之下 15.7%｜三線空排
櫃買 263.31 ▼7.72%｜空頭｜月線之下 22.1%｜三線空排

━━ 多方 ━━
▍PCB
XXXX 範例CCL廠  123.5  ▲3.2%｜CCL｜多頭｜✅ 符合進場｜營收年增 +35%（前 12%）
  └ 多頭突破五日線紅K、三線多排

▍半導體
...

━━ 空方 ━━
▍半導體
2330 台積電  2370  ▼1.9%｜製造｜空頭｜營收年增 +55%（前 18%）
  └ 空頭跌破五日線黑K
2308 台達電  1335  ▼9.8%｜電源供應器｜空頭｜營收年增 +20%（前 40%）｜⚠️ 價格為替代值（最佳賣價）
  └ 空頭跌破五日線黑K

觀察 45 檔｜觸發 5 檔（多方 3、空方 2）
⚠️ 昨收不一致（除權息或資料未更新）：XXXX
⚠️ 1 檔今日無成交或無報價，未評估：YYYY
營收年增：2026-09 月營收，1,977 檔上市櫃普通股排名（快照 11/07）
```

- 標題下方是加權、櫃買指數（14.3、D60），每個指數一行：現值與漲跌幅（取到小數兩位，以 MIS 昨收計算；回放以前一日收盤）、趨勢、相對月線（「月線之上／之下 x%」，小數一位；剛好相等為「月線上」；算不出 MA20 時不顯示）、三線排列（不是多排也不是空排時不顯示）。只用於顯示，不影響訊號。拿不到的指數不顯示，底部提醒：`⚠️ 大盤指數抓取失敗，未顯示`、`⚠️ 大盤指數沒有今天的報價，未顯示：櫃買`（回放為「當日沒有日 K」）、`⚠️ 大盤指數昨收不一致（資料未更新）：加權`（照常顯示）。
- 先列多方、再列空方（D26），各自依產業鏈族群分組，同一方向內每檔只出現一次；沒有觸發的方向不列出。
- 族群依 `industries` 的順序排列；族群內依子分類順序（上游到下游）排列，同子分類再依代號排列。
- 每檔顯示子分類與趨勢。符合進場規則時（5.5）接著標註「✅ 符合進場」；有營收年增時接著顯示（D58，見下一點）。現價為替代值時（8.2）在最後標註「⚠️ 價格為替代值（最佳買價／最佳賣價）」。
- 營收年增（D58）：當月營收 ÷ 去年當月營收 − 1，取到整數 %（例：`+1,250%`、`-13%`）；括號內為全部上市櫃普通股中由高到低的排名，「前 x%」= 名次 ÷ 檔數 × 100 無條件進位（第 1 名為「前 1%」）。值來自研究端每週產生的快照（D57、`RESEARCH_PLAN.md` 4.7）：營收月份為快照當時依 R26 可用的最新月份，還沒有該月營收（晚公告）或去年當月營收不是正數的股票不顯示。有任何一檔顯示時，底部加一行註明月份、檔數與快照日期。只是參考，不影響觸發規則、趨勢與「✅ 符合進場」，不列入規則檔指紋，不寫入訊號紀錄。
- 快照不能用時整則都不顯示營收年增，底部提醒一行：`⚠️ 找不到因子快照，未顯示營收年增`、`⚠️ 因子快照格式錯誤，未顯示營收年增`、`⚠️ 因子快照 11/07 已超過 10 天沒有更新，未顯示營收年增`（天數為 `settings.yaml` 的 `factor_snapshot.max_age_days`，從快照的產生日算）。回放模式不顯示，也不提醒：快照是現在的資料。
- 標題的時間為掃描時間（本機時間，時:分）。
- 漲跌幅以 MIS 參考價 `y` 計算，與看盤軟體一致；除權息日會與規則使用的昨收不同（見第 3 節）。回放模式沒有 MIS 資料，改用前一日收盤。
- 訊息底部彙總警告：昨收不一致（7.2）、無成交或無報價未評估（8.2）、大盤指數的提醒（14.3）、營收年增的說明或快照的提醒（D58）。
- 回放模式（`--replay`）的標題改為「【回放】2026-10-29（以收盤 K 棒計算）」，避免與盤中結果混淆。當日沒有日 K 的股票不評估，底部警告為「N 檔當日沒有日 K（無成交或資料未更新），未評估：XXXX」。
- Discord 單則訊息上限 2000 字（以 UTF-16 計算，與 Discord 相同），超過時依族群拆成多則；單一族群就超過上限時，在族群內逐檔再拆。從方向或族群中間開始的一則，開頭補上「━━ 空方 ━━（續）」「▍PCB（續）」。單一行就超過上限時（例：未評估的代號非常多）直接切開。`--dry-run` 印出時以「──── 第 1/2 則 ────」分隔。
- 沒有任何觸發時，仍推送一則「今日無符合標的」，讓使用者確認程式有正常執行。
- 使用 webhook 推送，不需要建立 bot。webhook 網址本身就是憑證，只放在 `.env`，log 與錯誤訊息中會遮蔽；訊息不觸發 @everyone 等提及。未設定時，`scan`（未加 `--dry-run`）以結束碼 2 結束；`update` 照常執行，但失敗時不會推送錯誤通知。

---

## 12. 專案結構

```
stock-screener/
├── CLAUDE.md                  # 給 Claude 的入口，指向本文件
├── PROJECT_PLAN.md            # 本文件：每日系統與共用部分
├── RESEARCH_PLAN.md           # 研究功能的規劃（M7 起）
├── REALTIME_PLAN.md           # 盤中即時系統的規劃（M12 起）
├── README.md
├── pyproject.toml
├── .env.example
├── .gitignore
├── config/
│   ├── settings.yaml
│   ├── watchlist.yaml
│   ├── rules.yaml
│   ├── backtest.yaml          # 訊號回測（14.1）與交易回測，只有研究指令會讀取（9.3）
│   ├── research.yaml          # 研究的設定（9.5），只有研究指令會讀取
│   ├── realtime.yaml          # 盤中即時系統（REALTIME_PLAN.md 4.2）：Shioaji 的請求、實測、錄製與對照、歷史分 K 的回補與品質檢查；只有 rt- 指令會讀取
│   └── daytrade.yaml          # 當沖：交易時段、3MA／5MA 的參數（之後加上當沖規則）；只有 rt- 指令會讀取
├── src/screener/
│   ├── __main__.py            # CLI：update / scan / analyze；研究指令（events、backtest、signal-report、market-update 等）與即時系統的 rt- 指令執行時才匯入
│   ├── config.py
│   ├── logging_setup.py       # 終端＋每日 log 檔
│   ├── models.py              # Trend, Pivot, StockInfo, DailyBar, StockContext, Signal, 除權息與公司行動、訊號紀錄
│   ├── http.py                # 請求間隔、逾時與重試（FinMind、MIS、Discord 共用）
│   ├── data/
│   │   ├── base.py            # 資料層介面：PriceStore、EventStore、ScanStore、IndexStore、DailyPriceSource、QuoteSource、IndexPriceSource、IndexQuoteSource、EventSource
│   │   ├── db.py
│   │   ├── finmind.py         # 日 K、大盤指數的日 K、除權息、減資、面額變更
│   │   ├── isin.py            # 證交所 ISIN 清單：上市日／上櫃日
│   │   ├── factor_snapshot.py # 營收年增快照的格式與讀寫：研究端寫入、scan 唯讀（D57）
│   │   └── mis.py             # 個股與大盤指數的盤中報價
│   ├── analysis/
│   │   ├── indicators.py
│   │   ├── pivots.py
│   │   ├── trend.py
│   │   ├── context.py         # 由日 K 建立 StockContext
│   │   ├── adjustment.py      # 還原權息（後還原，14.2）
│   │   ├── market.py          # 升降單位與漲跌停價（5.5、14.1）
│   │   ├── market_index.py    # 大盤指數的趨勢、月線與三線排列（14.3）：scan 與成績單共用
│   │   ├── numeric.py         # 消除浮點誤差
│   │   └── volume_estimate.py # 盤中預估全日量的比例：依平均成交值分組（14.4、D63）
│   ├── rules/
│   │   ├── base.py            # Rule 介面與註冊表
│   │   ├── conditions.py      # 第 3 節的名詞定義，規則共用
│   │   ├── filters/           # above_ma20（多方）、below_ma20（空方）
│   │   ├── trigger/           # E1、E2、E4、E6 各一檔；E3、E5 在 ma_alignment.py
│   │   ├── entry/             # 進場規則（5.5）：bull_ma5_entry
│   │   └── exit/              # 出場規則（5.4）：below_ma_exit、max_hold_exit，只用於交易回測
│   ├── engine.py
│   ├── notify/
│   │   ├── base.py            # 推播介面：Notifier
│   │   ├── message.py         # 組成訊息、拆成多則（研究的報告共用）、錯誤通知（第 11 節）
│   │   └── discord.py         # Discord webhook
│   ├── formatting.py          # 顯示用的數字格式：四捨五入（10.3、D61）
│   ├── backtest/              # 訊號回測（14.1）與交易回測（RESEARCH_PLAN.md 4.2）
│   │   ├── signals.py         # 產生歷史訊號、標記、報酬
│   │   ├── stats.py           # 分組統計
│   │   ├── report.py          # 終端摘要、CSV、Plotly 圖表報表
│   │   ├── trades.py          # 交易回測：進場訊號與出場、帳戶模擬、績效
│   │   └── trade_report.py    # 交易回測的終端摘要、CSV 與圖表報表
│   ├── research/              # 研究程式（M7 起，RESEARCH_PLAN.md 第 5 節）
│   │   ├── signal_report.py   # 訊號成績單的計算：一致性、報酬、基準、除權息調整
│   │   ├── signal_report_output.py  # 成績單的 Discord 訊息與明細 CSV
│   │   ├── universe.py        # 全市場的動態股票池（M8）
│   │   ├── factor_eval.py     # 單因子評估（M9）：Rank IC、分位數、換手、產業中性
│   │   ├── factor_study.py    # 把因子跑過評估，整理成表格
│   │   ├── factor_output.py   # 因子報告：終端摘要、CSV、Plotly 報表
│   │   ├── portfolio.py       # 組合回測與模擬組合（M10）：換股日、排名、帳戶模擬、績效
│   │   ├── portfolio_output.py  # 終端摘要、CSV、Plotly 報表與月報訊息
│   │   ├── portfolio_store.py # paper_portfolio.db：模擬組合每次換股的排名
│   │   ├── factor_snapshot.py # 因子快照的計算（M11）：全部上市櫃普通股的營收年增與排名
│   │   ├── trade_factors.py   # 交易回測的因子挑選與訊號分組（M11）
│   │   ├── factors/           # 因子定義（M9）：寬表、註冊表、價量、規則分數、趨勢、基本面
│   │   └── market/            # 全市場資料（M8）：證交所、櫃買中心、公開資訊觀測站的請求與解析、market.db、品質檢查、與觀察清單並列
│   ├── realtime/              # 盤中即時系統（M12 起，REALTIME_PLAN.md 4.3）：每日系統、共用模組與研究程式都不匯入
│   │   ├── config.py          # realtime.yaml、daytrade.yaml、.env 的 Shioaji 金鑰
│   │   ├── shioaji_source.py  # 登入、查詢（間隔與重試）、訂閱；唯一匯入 shioaji 的模組，連線時才匯入
│   │   ├── timestamps.py      # Shioaji 的 ts
│   │   ├── history.py         # 歷史分 K、逐筆成交的解析與摘要，轉成 REALTIME_PLAN.md 第 2 節的 K 棒
│   │   ├── ticks.py           # 錄製的即時成交 → 成交
│   │   ├── bars.py            # 逐筆成交 → 1／3／5 分 K（純函式）
│   │   ├── indicators.py      # 3MA、5MA、均價線、VP（純函式）
│   │   ├── recorder.py        # 錄製檔（data/ticks/YYYY-MM-DD.jsonl.gz）的寫入與讀取
│   │   ├── intraday.py        # intraday.db（歷史 1 分 K、查過的股日、查詢紀錄）的讀寫（M13）
│   │   ├── backfill.py        # 回補的規劃：起點、要查的股日、區間與順序、流量的預估（M13，純函式）
│   │   ├── quality.py         # 品質檢查：1 分 K 合起來和日 K 比對（M13，純函式）
│   │   ├── exclusions.py      # 研究與回測排除的股日（M13，REALTIME_PLAN.md L26、L27）
│   │   ├── lines.py           # 四條線的歷史值：每根 1 分 K 走完時的值（M13，純函式）
│   │   ├── daydata.py         # 一個股日的資料與規則看得到的範圍（M13）
│   │   ├── stockdays.py       # 從 intraday.db 與 screener.db（唯讀）讀出每個股日（M13）
│   │   ├── rules/             # 當沖規則的註冊表（M13）：base.py、early_volume.py
│   │   ├── simulate.py        # 當沖回測的成交、出場、成本與統計（M13，純函式）
│   │   └── volume_study.py    # D52 的研究：早盤量、量能曲線（M13，純函式）
│   └── jobs/
│       ├── daily_update.py
│       ├── corporate_events.py  # 抓取除權息與公司行動、對照官方參考價
│       ├── intraday_scan.py
│       ├── backtest.py
│       ├── trade_backtest.py  # 交易回測
│       ├── signal_report.py   # 訊號成績單（研究頻道）
│       ├── market_update.py   # 全市場資料的回補與更新（M8）
│       ├── market_check.py    # 全市場資料的品質報告（M8）
│       ├── factor_report.py   # 單因子研究（M9）
│       ├── portfolio_backtest.py  # 組合回測（M10）
│       ├── portfolio_track.py # 模擬組合（M10）
│       ├── factor_snapshot.py # 因子快照（M11），scan 顯示營收年增用
│       ├── rt_probe.py        # Shioaji 實測（M12）
│       ├── rt_record.py       # 盤中錄製（M12）
│       ├── rt_bars.py         # 組 K 棒、算四條線與三方對照（M12）
│       ├── rt_backfill.py     # 回補歷史 1 分 K 到 intraday.db（M13）
│       ├── rt_check.py        # 1 分 K 的品質檢查與排除清單（M13）
│       ├── rt_backtest.py     # 當沖回測（M13）
│       ├── rt_volume.py       # D52 的研究：早盤量、量能曲線（M13）
│       └── analyze.py         # 工具指令：輸出轉折點與趨勢
├── scripts/
│   └── register_tasks.ps1     # 在 Windows 工作排程器註冊 scan、update、weekly、market、portfolio、snapshot（第 14 節）
├── tests/
│   ├── fixtures/              # 手工構造的 K 棒資料（CSV，開頭註解寫明預期結果的推導）、MIS 實際回應（JSON）
│   ├── data/                  # 資料庫、FinMind 與 MIS（以假的 session 測試，不連網）
│   ├── jobs/
│   ├── notify/                # 訊息格式與 Discord（以假的 session 測試，不連網）
│   ├── analysis/
│   ├── backtest/
│   ├── research/
│   ├── realtime/              # 即時系統（假的 Shioaji 連線，不連網；fixtures/realtime/ 為手工構造的逐筆成交）
│   └── rules/
├── data/                      # SQLite（screener.db；研究的 market.db）、MIS 原始快照、回測與研究輸出（不進版控）
└── logs/                      # 不進版控
```

盤中即時系統的資料（`data/realtime/`、`data/ticks/`，M13 起的 `intraday.db`、`realtime.db`）與之後里程碑的程式見 `REALTIME_PLAN.md` 4.3。

CLI：

```
python -m screener update                    # 盤後更新資料庫
python -m screener update --since 2020-06-01  # 把日 K 往前回補到該日（回測使用）
python -m screener events                    # 抓取除權息、減資與面額變更（回測使用）
python -m screener scan                      # 盤中掃描並推播
python -m screener scan --dry-run            # 只印在終端，不推播
python -m screener scan --replay 2026-10-29            # 以該日日 K 當作「今日」重跑並推播，供非交易時段測試與展示
python -m screener scan --replay 2026-10-29 --dry-run  # 回放，但只印在終端
python -m screener analyze 2330 2454                   # 印出轉折點與趨勢，供檢查分析結果
python -m screener analyze 2330 --date 2026-10-29      # 以該日日 K 當作「今日」
python -m screener backtest                            # 訊號回測（14.1）
python -m screener backtest --rules-file config/rules_test.yaml --rules range_breakout_volume --horizon 10
python -m screener trade-backtest                      # 交易回測：觀察段的全部組合（RESEARCH_PLAN.md 4.2）
python -m screener trade-backtest --validate --max-positions 5 --pick nearest_ma  # 驗證段只檢查選定的一組
python -m screener signal-report                       # 上一週的訊號成績單，推播到研究頻道（RESEARCH_PLAN.md 4.1）
python -m screener signal-report --end 2026-11-13 --dry-run  # 指定期間的最後一天，只印在終端
python -m screener market-update                       # 全市場資料：補抓到昨天，第一次從 2015 年回補（RESEARCH_PLAN.md 4.3）
python -m screener market-check                        # 全市場資料的品質報告
python -m screener backtest --universe market          # 以全市場股票池回測，並與觀察清單並列
python -m screener trade-backtest --universe market
python -m screener factor-report                       # 單因子研究（RESEARCH_PLAN.md 4.4、4.5）
python -m screener factor-report --factors ep,mom_12_1 # 只跑指定的因子
python -m screener portfolio-backtest                  # 組合回測：觀察段的全部組合（RESEARCH_PLAN.md 4.6）
python -m screener portfolio-backtest --validate --factor rev_yoy --top-n 20 --pick top_value  # 驗證段只檢查選定的一組
python -m screener portfolio-track                     # 模擬組合：換股週產生名單並推播到研究頻道
python -m screener portfolio-track --dry-run           # 只印在終端，不寫入、不推播
python -m screener factor-snapshot                     # 因子快照：營收年增與排名，寫到 data/factor_snapshot.csv（RESEARCH_PLAN.md 4.7）
python -m screener factor-snapshot --dry-run           # 只印摘要與觀察清單的值，不寫檔
python -m screener trade-backtest --validate --max-positions 5 --pick rev_yoy  # 交易回測的因子挑選（RESEARCH_PLAN.md 4.7）
python -m screener rt-probe                            # Shioaji 實測（REALTIME_PLAN.md 7.1；用 .venv-realtime 的 python）
python -m screener rt-record                           # 盤中錄製：開盤前啟動，到 13:35 或 Ctrl+C
python -m screener rt-bars --date 2026-11-18 --source ticks  # 組 K 棒、算四條線，輸出和台股大學堂對照用的清單
python -m screener rt-backfill                         # 回補歷史 1 分 K 到 intraday.db，當天的流量到 450 MB 停止（REALTIME_PLAN.md 7.2）
python -m screener rt-backfill --dry-run               # 只列出要查的區間與預估流量，不登入
python -m screener rt-check                            # 1 分 K 合起來和 screener.db 的日 K 比對，輸出品質報告與排除清單
python -m screener rt-backtest --rules early_volume    # 當沖回測：daytrade.yaml 的規則（REALTIME_PLAN.md 7.2 第 6 點）
python -m screener rt-volume                           # D52 的研究：早盤量與量能曲線（REALTIME_PLAN.md 7.2 第 7 點）
```

`--replay` 與 `--dry-run` 是獨立旗標。回放模式以資料庫中該日（含）以前的日 K 建立 StockContext，該日 K 棒視為「今日」（`is_tentative = false`）；不呼叫 MIS，因此不做交易日與一致性檢查。未加 `--dry-run` 時照常推播，標題標示「回放」（第 11 節）。

---

## 13. 開發準則

- Python 3.11 以上，全面使用 type hints；資料結構使用 `dataclass`。
- 主要套件：pandas、requests、PyYAML、python-dotenv、pytest；研究專用套件放在選用依賴群組 `research`（10.4），目前為 plotly（回測報表，D36）；盤中即時系統的套件放在選用依賴群組 `realtime`，目前為 shioaji（版本固定，只裝在 `.venv-realtime`，`REALTIME_PLAN.md` L14）。新增依賴前先說明理由。
- 參數一律來自設定檔，程式中不得出現魔術數字。
- 轉折點、趨勢判斷（含破位修正）與每條規則都必須有單元測試，使用 `tests/fixtures/` 的手工 K 棒資料，不依賴網路。
- 網路請求要有 timeout、重試與 log。
- log 寫入 `logs/`，記錄每次執行的抓取筆數、觸發結果與錯誤。
- 機密資訊只能放在 `.env`；`.env`、`data/`、`logs/` 加入 `.gitignore`。
- README 需包含：專案簡介、架構圖、安裝與設定、如何新增規則、免責聲明（非投資建議）。

---

## 14. 里程碑

| 階段 | 內容 | 完成標準 | 狀態 |
|---|---|---|---|
| M0 | 專案骨架、設定載入、logging、CLI 入口、`.env.example` | `python -m screener --help` 可執行 | 完成（2026-10-30） |
| M1 | 盤後資料：FinMind 抓取、單位轉換、寫入 SQLite、回補 | `screener update` 能建立並更新資料庫 | 完成（2026-10-31） |
| M2 | 分析核心：均線、轉折點、趨勢判斷與破位修正＋測試 | 測試全數通過；能對任一檔輸出轉折點與趨勢 | 完成（2026-10-31） |
| M3 | 規則引擎：介面、註冊表、前置條件、多方 E1–E3、空方 E4–E6＋測試 | `screener scan --replay <日期>` 能用歷史資料跑出結果 | 完成（2026-10-31） |
| M4 | 盤中資料：MIS 抓取、暫定 K 棒、交易日與一致性檢查 | 盤中 `screener scan --dry-run` 正確輸出 | 完成（2026-11-03） |
| M5 | Discord 推播、錯誤通知、排程設定範例（以 Windows 工作排程器為主；執行時電腦須開機） | 交易日 13:10 自動收到訊息 | 完成（2026-11-02） |
| M6 | 訊號回測：回補 2020-06 起的日 K、除權息與公司行動資料、還原價、歷史訊號的報酬統計（14.1） | `screener backtest` 輸出各規則的統計，並手算數例供使用者對照 | 完成（2026-11-01） |
| M7–M11 | 研究功能：訊號紀錄與追蹤、全市場資料、單因子研究、組合回測與模擬組合、回饋到每日選股 | 見 `RESEARCH_PLAN.md` 第 4 節 | M7 完成（2026-11-07，`RESEARCH_PLAN.md` 4.1）；M8 完成（2026-11-08，4.3）；M9 完成（2026-11-08，4.4、4.5）；M10 完成（2026-11-14，4.6）；M11 完成（2026-11-11，4.7） |
| — | 交易回測：模擬 5.4、5.5 的進出場，含挑選與部位上限 | 見 `RESEARCH_PLAN.md` 4.2 | 完成（2026-11-07，D56） |
| — | 盤中預估全日量：13:10 的爆量以預估全日量判斷 | 見 14.4 | 實作完成（2026-12-04，D63），2026-12-07 起每天執行；還沒有出現 E2，第一個 E2 時確認明細 |
| — | 大盤指數：推播與成績單顯示加權、櫃買指數，只用於顯示 | 見 14.3、`RESEARCH_PLAN.md` 4.1 | 完成（2026-11-21 實作，合併後的檢查都通過，14.3） |
| M12–M16 | 盤中即時系統：Shioaji 接入與實測、盤中資料研究、即時服務、看盤網頁、下單（待使用者決定） | 見 `REALTIME_PLAN.md` 第 7 節 | M12 完成（2026-11-19，`REALTIME_PLAN.md` 7.1）；M13 完成（2026-12-04，回補、品質檢查、回測工具、D52 的研究，`REALTIME_PLAN.md` 7.2）；M14–M16 未開始 |

M4、M5 的驗證：

- 已驗證（2026-10-31，週六）：以 MIS 回傳的 10/30 收盤資料跑盤中流程，結果與 `--replay 2026-10-30` 完全相同（觸發 65 檔）；週末執行 `scan --dry-run` 判定為非交易日後結束；`--replay 2026-10-30` 實際推播到 Discord，拆成 2 則（1,955、933 字）；兩個排程已在工作排程器註冊。
- 盤中實測（2026-11-02）：13:10 排程自動執行，13:10:59 推播 1 則（觸發 12 檔：多方 4、空方 8），整個流程約 1 分鐘；昨收全部一致；MIS 沒有遇到頻率限制。成交價 `z` 為 `-` 的有 265 檔，重新查詢後仍有 255 檔改用最佳買價，原因是 `z` 只代表最近一次更新有沒有成交（8.2），已改為先用最後一筆成交 `trade.z`（D47）。
- 確認（2026-11-03～06）：改用 `trade.z` 後替代價 4 天都是 0 檔（修正前 255 檔），290 檔全部評估；13:10 排程約 25～45 秒完成；21:00 盤後更新每天寫入 290 筆，約 5 分鐘；昨收不一致只有 3289 宜特 11/05（除息，官方 127 → 125.4）。週六執行 `scan --dry-run` 判定為非交易日後結束。實際環境這幾天沒有失敗，錯誤通知仍只由測試涵蓋。

排程（M5、M7、M8、M10、M11）：`scripts/register_tasks.ps1` 註冊兩個週一至週五的工作與四個每週的研究工作，時間可用參數調整（`-ScanTime`、`-UpdateTime`、`-WeeklyTime`、`-MarketTime`、`-PortfolioTime`、`-SnapshotTime`）：

| 工作 | 預設時間 | 指令 | 錯過時（例：關機） |
|---|---|---|---|
| `stock-screener-scan` | 13:10 | `python -m screener scan` | 不補跑：收盤後才推播盤中結果沒有意義 |
| `stock-screener-update` | 21:00 | `python -m screener update` | 開機後補跑 |
| `stock-screener-weekly` | 週六 10:00 | `python -m screener signal-report` | 開機後補跑（R3）；研究功能，失敗時錯誤通知推到研究頻道 |
| `stock-screener-market` | 週六 09:00 | `python -m screener market-update` | 開機後補跑（R9）；研究功能，補抓上一週的全市場資料（約 15 次請求），失敗時錯誤通知推到研究頻道 |
| `stock-screener-portfolio` | 週六 09:30 | `python -m screener portfolio-track` | 開機後補跑（R36）；研究功能，只有換股週會推播，失敗時錯誤通知推到研究頻道 |
| `stock-screener-snapshot` | 週六 09:45 | `python -m screener factor-snapshot` | 開機後補跑（R41）；研究功能，寫入 scan 顯示營收年增用的快照（D57），不推播；`market.db` 還沒更新到上週五時失敗並通知研究頻道（開機補跑時可能比 `market-update` 先跑，之後手動再執行一次） |

以目前使用者身分執行，電腦須開機且已登入；使用電池時也會執行。國定假日照常觸發，scan 判定為非交易日後結束。

盤中即時系統另有一個工作 `stock-screener-rt-backfill`（M13，`REALTIME_PLAN.md` L19）：平日 14:30 以 `.venv-realtime` 執行 `rt-backfill`，錯過時不補跑（開機時間可能在盤中，盤中 kbars 有次數限制），不在 `register_tasks.ps1` 裡，由使用者另外註冊（README）。回補在 2026-12-03 完成，使用者決定保留這個工作（2026-12-04），每天補前一個交易日。

### 14.1 M6：訊號回測（完成）

以歷史日 K 逐日回放規則，統計每條規則觸發後的報酬，並與同期基準比較，用來判斷規則有沒有優勢、比較參數的好壞。只看觸發訊號、不模擬交易；交易回測是另外的工作（5.4、5.5、第 14 節）。

**定義（D32）**

| 項目 | 定義 |
|---|---|
| 期間 | 日 K 從 2020-06-01 起回補，訊號從 2021-01-01 起算，讓每個訊號都有完整的 120 根計算區間（4.1）；到資料庫最後一個交易日為止 |
| 訊號 | 以回放模式逐日計算（收盤 K 棒，第 12 節），規則與參數同 `rules.yaml`。判斷訊號用未還原價格，與每日推播一致（D8、D34） |
| 掛牌前 | 上市日／上櫃日（證交所 ISIN 清單）之前的興櫃交易，以及掛牌後前五個交易日沒有漲跌幅限制，不產生訊號、也不列入基準；K 棒仍用於計算均線與轉折點（D38）。不在 ISIN 清單中的股票（例：已下市）無法排除，照常回測並在 log 警告；資料庫沒有日 K 的股票不列入 |
| 進場價 | 訊號當日收盤 |
| 持有天數 | 1、3、5、10、20 個交易日；訊號之後不足 N 個交易日的，不列入該天數的統計 |
| 報酬 | 以還原權息後的收盤價計算（14.2）：還原收盤[t+N] / 還原收盤[t] − 1；空方取負號 |
| 最大有利／不利幅度 | 持有 N 日內，以還原後的最高、最低價相對進場價計算，供日後設定停損停利參考 |
| 基準 | 同一天觀察清單所有有日 K 的股票，持有 N 日報酬的等權平均；超額報酬 = 方向報酬 − 同方向的基準報酬 |
| 交易成本 | 同時列出未扣與扣除成本。來回成本 = 手續費率 × 折扣 × 2 ＋ 證交稅 0.3%；手續費 0.1425%、2.8 折（D53），合計約 0.38%。下方第一次回測的數字用不打折的 0.585% |
| 觀察清單 | 用目前的清單（存活者偏差，見下方已知限制） |
| 樣本切分 | 2021-01-01～2024-12-31 為觀察段，可據以調整參數；2025-01-01 以後為驗證段，只用來驗證，不據以調整 |
| 重複訊號 | 同時列出「全部訊號」與「去重」：同一檔、同一規則，距離上次計入不到 5 個交易日的訊號不計 |
| 漲跌停 | 多方訊號當日收在漲停價、空方訊號收在跌停價的標記出來，另列排除後的結果（實際很難成交）。漲跌停價 = 參考價（昨收；除權息日為除權息參考價）± 10%，依證交所升降單位取到可成交的價位 |
| 空方 | 報酬取負號，不計融券或借券成本 |
| 跳空事件 | 訊號日之前 120 根 K 棒（含當天）內，有單次價格調整幅度 ≥ 3% 的除權息、減資或面額變更（\|1 − 調整因子\| ≥ 3%）的訊號標記出來，另列排除後的結果；並以還原價重算一次規則作為對照（D34） |

### 14.2 除權息、減資與面額變更（M6）

回測的報酬要還原權息，否則除權息的跳空會被當成下跌：空方規則看起來變好、多方規則被低估。

- 資料集（2026-10-31～11-01 實測，免費方案都可用；`TaiwanStockPriceAdj` 還原股價需付費會員，不使用）：

  | 資料集 | 用途 | 注意事項 |
  |---|---|---|
  | `TaiwanStockDividend` | 股利金額 | 現金股利 = `CashEarningsDistribution` + `CashStatutorySurplus`，股票股利 = `StockEarningsDistribution` + `StockStatutorySurplus`（只取盈餘那一欄會少算）。現金股利歸到 `CashExDividendTradingDate`、股票股利歸到 `StockExDividendTradingDate`，兩者可能不同天；其中一個空白時用另一個。查詢的日期過濾套在權利分派基準日（比除權息交易日晚 6～10 天），迄日要往後放寬（`research.yaml` 的 `events.dividend_lookahead_days`，30 天），再依交易日濾回。現金增資除權只記認購比率與價格，不在股利金額中 |
  | `TaiwanStockDividendResult` | 官方除權息前後價格 | 還原時優先使用（D37）；`date` 即除權息交易日。包含現金增資除權 |
  | `TaiwanStockCapitalReductionReferencePrice` | 減資 | 逐檔查詢。因子 = `PostReductionReferencePrice` / `ClosingPriceonTheLastTradingDay` |
  | `TaiwanStockSplitPrice` | 面額變更、分割、反分割 | 不分股票，一次回傳全市場（2015 年以來 35 筆：面額變更 24、反分割 6、分割 4、未標示 1）。因子 = `after_price` / `before_price`。2021 年以來觀察清單有 4 檔：6531 愛普、6415 矽力-KY、5536 聖暉、2327 國巨 |
  | 證交所 ISIN 清單（非 FinMind） | 上市日／上櫃日 | `isin.twse.com.tw/isin/C_public.jsp?strMode=2`（上市）與 `strMode=4`（上櫃），Big5 編碼的 HTML，只列目前掛牌的證券。日期是在目前市場掛牌的日子：上櫃轉上市者記轉上市日，轉市前的上櫃期間也會被排除（D38）。觀察清單 290 檔全部查得到，market 與 watchlist.yaml 一致；2020 年以後掛牌的有 36 檔 |

- 還原方法沿用 Taiwan-Quant-Research 專案的 `ingestion/adjustment.py`（D33），採後還原：最新一天的價格不變，把歷史價格往下折算。
  - 除權息的調整因子：有官方公告的前後價格時 = 參考價 / 除權息前收盤（D37）；沒有時以股利金額代入證交所公式，參考價 = (前一日收盤 − 現金股利) / (1 + 股票股利 / 10)，因子 = 參考價 / 前一日收盤。
  - 減資與面額變更的因子直接取官方公告的「事件後參考價 / 事件前收盤價」，不自行推導。
  - 每一天的累積因子 = 該日「之後」所有事件因子的乘積，不含事件當天；含當天會把當天價格多折一次。
  - 同一天的多筆除權息先把金額加總再代入公式；同一天的除權息與公司行動，兩個因子相乘。
  - 事件日是休市日時（例：2024-07-25 凱米颱風），順延到之後的第一個交易日；晚於最後一個交易日的事件不影響任何報酬，略過。
  - 還原價不四捨五入：低價股還原到個位數後，四捨五入的誤差會直接變成報酬誤差。
  - 原專案以真實事件對照官方參考價驗證（有官方參考價的 458 筆事件，最大誤差 0.07%），測試案例一併移植。
- 本專案的交叉驗證（`events` 執行後寫入 log，2026-11-01 觀察清單 290 檔）：以股利金額計算的參考價與官方比對 1,778 筆，差異超過 `events.reference_tolerance_pct`（0.5%）的 15 筆（最大 5.8%，多為同日另有現金增資）；官方有、股利資料沒有的 96 筆，多為現金增資除權（例：3321 同泰 2025-12-05 由 23.0 除權為 18.97）。因此改以官方前後價格為優先（D37）。實際上，掛牌後（可產生訊號的期間）的股利事件全部都有同一天的官方結果，股利金額的公式只是備援；也沒有股利事件與官方結果落在不同交易日而被重複還原的情況。
- 已知的資料疑點（2026-11-01 檢查，照官方資料還原，維持 D37）：官方除權息結果 1,879 筆中，有 6 筆當天的最高或最低價超出「以官方參考價計算的漲跌停」範圍，代表當天實際的參考價不是官方數字：

  | 代號 | 日期 | 官方前 → 後 | 當天高／低／收 | 以前一日收盤計算的漲跌停 |
  |---|---|---|---|---|
  | 2464 盟立 | 2026-09-02 | 184.5 → 182.3 | 202 / 181.5 / 202 | 吻合 |
  | 3234 光環 | 2023-07-11 | 29.25 → 26.92 | 30.45 / 27.95 / 29.1 | 吻合 |
  | 3321 同泰 | 2025-12-05 | 23.0 → 18.97 | 21.9 / 19.3 / 20.65 | 兩種都不吻合 |
  | 4991 環宇-KY | 2025-12-22 | 192.5 → 189.42 | 211.5 / 200 / 211.5 | 吻合 |
  | 6209 今國光 | 2021-09-01 | 30.95 → 30.51 | 34 / 30.8 / 31.25 | 吻合 |
  | 6834 天二科技 | 2026-10-02 | 119.5 → 115.48 | 131 / 118 / 131 | 吻合（收盤 131 即漲停） |

  影響很小：持有期間跨過這些日子的訊號，持有 5 日 4 個、20 日 23 個（共 59,876 個），報酬誤差即調整因子的偏差（例：3234 因子 0.92，約 8.7%）。減資與面額變更 30 筆都在漲跌停範圍內。
- 資料庫只存原始事件（新增除權息、官方除權息結果、公司行動、上市櫃日與查詢期間等資料表），還原價在讀取時計算。後還原的因子取決於之後發生的事件，存進資料庫的還原價在下一次除權息後就過期了。
- 請求數：`update --since` 每檔 1 次（290 檔約 5 分鐘，2020-06 起共寫入 441,587 筆）；`events` 每檔 3 次加上全市場面額變更 1 次，免費方案每小時約可查 200 檔，超過上限時中止，一小時後重新執行會從中斷處繼續，當天已查過的股票不會重複查詢（7.1）。證交所 ISIN 清單每次 2 次請求，不佔 FinMind 額度。

**實作項目**

1. 往前回補日 K：`update` 新增往前回補的方式（例：`--since 2020-06-01`）；目前只會補資料庫最後一筆之後的資料。
2. 除權息與公司行動：抓取 14.2 的資料集、寫入資料庫，移植還原計算與測試。
3. 產生歷史訊號：逐日回放，記下日期、代號、規則、方向、趨勢、收盤價，以及跳空事件與漲跌停的標記。
4. 計算報酬：各持有天數的方向報酬、最大有利／不利幅度、基準報酬與超額報酬。
5. 統計與報表：依規則、方向、持有天數統計次數、勝率（方向報酬 > 0 的比例）、平均、中位數、平均超額報酬、扣成本後的平均；分觀察段與驗證段、全部與去重、含與不含漲跌停及跳空事件。終端印出摘要（預設持有 5 日，`--horizon` 可改），輸出到 `data/backtest/`（不進版控）：每個訊號一列的明細 `signals.csv`、所有分組的統計 `summary.csv`。
6. 還原價對照：以還原價重算規則再跑一次，比較訊號與報酬的差異，作為日後是否修改 D8 的依據（D34）。
7. 圖表報表（D36）：以 Plotly 產生 `data/backtest/report.html`，用瀏覽器開啟，滑鼠停留可看數字、可縮放與開關系列；圖表程式庫內嵌在檔案中，離線也能看。單一持有天數的圖使用與終端摘要相同的天數（預設 5 日，`--horizon` 可改）。
   - 總覽熱圖：規則 × 持有天數的平均超額報酬，觀察段與驗證段各一張；優於基準為藍、劣於基準為紅。
   - 觀察段 vs 驗證段：各規則的平均超額報酬並排的長條圖；驗證段明顯變差的規則，可能是參數貼合了過去。
   - 累積超額報酬曲線：依訊號日期累加各規則的超額報酬，標示驗證段的起點；看優勢是穩定累積，還是集中在某段行情。
   - 最大有利／不利幅度散佈圖：每個訊號一點，供日後設定停損停利參考。
8. CLI 與設定：`python -m screener backtest`；持有天數、成本、樣本切分日、去重天數、跳空門檻等放在設定檔。另有兩個選項（D35）：
   - `--rules-file <檔案>`：用另一份規則檔回測，預設為 `config/rules.yaml`。`rules.yaml` 同時是每日推播的設定，在裡面新增或修改規則，下一個交易日就會生效；新規則或不同參數先寫在另一份規則檔回測，確認後再搬進 `rules.yaml`。
   - `--rules <id,id>`：只回測指定的規則，縮短執行時間。
   - 回測不會自動執行。新增規則後再執行一次 `backtest`，新規則就會納入，回測程式不需要修改。
   - 每次回測都算到資料庫最後一天（每日的 `update` 會自動補上新的日 K），但除權息與公司行動要手動執行 `events` 才會更新。事件資料只查到上次執行 `events` 的那天；有股票的日 K 比它新時，終端摘要與 log 提醒先執行 `events`，但照常回測（D41）。
9. 測試：報酬、基準、去重、漲跌停、還原計算；確認每個訊號只用到當天（含）以前的資料。
10. 文件：本節、第 12 節專案結構與 README。

**完成標準**：`python -m screener backtest` 對 2021-01-01 至資料庫最新一天輸出各規則的統計與圖表報表；手算數個訊號的報酬與基準，列出供使用者對照。

**第一次回測（2026-11-01，規則同當時的 `rules.yaml`）**

- 期間 2021-01-01～2026-10-30，290 檔，訊號 59,876 個（去重後 56,637），執行約 4.5 分鐘。漲跌停鎖死 6.2%、跳空事件 22.1%。
- 手算驗證三個訊號，報酬、基準、超額報酬與 CSV 一致到小數第四位：6531 愛普 2025-06-05 盤整長紅爆量過前高（持有 10 日內除息 6.99 元，還原後 +3.16%）、4760 勤凱 2022-09-26 盤整長黑破前低（空方 +2.75%）、8027 鈦昇 2021-06-02 空頭跌破五日線黑K（持有 20 日內有一筆只有官方結果的除權，空方 +5.25%）。
- 持有 5 日的平均超額報酬（去重、排除漲跌停鎖死），觀察段 → 驗證段：多頭突破五日線紅K +0.08% → +0.10%；盤整長紅爆量過前高 −0.16% → −0.59%；三線多排 −0.18% → −0.15%；空頭跌破五日線黑K 0.00% → +0.13%；盤整長黑破前低 +0.19% → +0.49%；三線空排 +0.12% → +0.24%。各規則的超額報酬都在 ±1% 以內；平均報酬（未減基準）扣除來回成本 0.585% 後，12 個組合中 8 個為負。
- 盤整長紅爆量過前高約一半的訊號收在漲停：含漲停時持有 5 日超額為 +0.44% → +0.31%、20 日 +1.67% → +2.67%；排除後轉為負值。這條規則的表現取決於收漲停的訊號能否成交。
- 還原價對照（D34）：兩種價格判斷出的訊號有 93%～98% 相同，各規則持有 5 日的超額差距在 0.11 個百分點以內，目前不需要修改 D8。

**已知限制**

- 回放用收盤 K 棒，實際推播是 13:10 的暫定 K 棒（D22）：收盤前消失或收盤才出現的訊號不同，結果偏樂觀。歷史沒有 13:10 的盤中價，只能日後以每日推播的紀錄（`signals`）比對。
- 觀察清單是 2026-10-30 依當時的成交量與熱門族群挑選，存活者偏差使結果偏好看；與同一清單的基準比較可抵消一部分。
- 觸發次數少的組合（例：某條規則的驗證段）統計意義有限，報表一律列出樣本數。
- 還原價對照只還原價格，成交量不調整：除權（配股）後股數增加，同一天前後的成交量不能直接比較。

### 14.3 大盤指數的顯示（規格，2026-11-21）

13:10 的推播與每週的訊號成績單加上加權指數與櫃買指數，只用於顯示（D60）。

起因：2026-11-16～20 的成績單中，空方訊號勝率 99%、平均 +19.40%，超額報酬卻只有 +0.40%，可見訊號的漲跌大部分來自大盤。使用者因此提議：大盤多頭時看多方訊號，空頭時看空方，盤整時兩邊都看。觀察段的試算（`RESEARCH_PLAN.md` 第 8 節，2026-11-21）有兩個結果：大盤現在的趨勢預測不了大盤之後 5 日、20 日的漲跌；訊號依大盤分組後，各組也沒有一致的差距。所以大盤不做成篩選規則，只當作看推播時的參考；成績單則用實際推播的訊號，繼續檢查這個想法。

**定義**

| 項目 | 定義 |
|---|---|
| 指數 | 加權：發行量加權股價指數（FinMind `TAIEX`、MIS `tse_t00.tw`）。櫃買：櫃買指數（FinMind `TPEx`、MIS `otc_o00.tw`）。都用價格指數，與看盤軟體相同 |
| 歷史日 K | `update` 向 FinMind `TaiwanStockPrice` 查詢（`data_id` 為 `TAIEX`、`TPEx`；2026-11-21 實測免費方案可用，11/20 的收盤與 MIS 相同），只存開、高、低、收。指數的成交量單位與個股不同，不存 |
| 盤中暫定 K 棒 | MIS 的 `o`、`h`、`l` 與現值 `z`，昨收用 `y`。指數的回應沒有 `v`、`b`、`a`（2026-11-21 實測），因此另寫解析；`z` 沒有值時不顯示該指數 |
| 趨勢 | 同 4.1、4.2，參數用 `rules.yaml` 的 `trend`，盤中包含暫定 K 棒（D22）。日 K 不足時為「資料不足」（D23） |
| 月線 | 現值相對今日 MA20，例「月線之上 3.2%」「月線之下 15.7%」：\|現值 ÷ MA20 − 1\| × 100，取到小數一位；剛好相等時顯示「月線上」；算不出 MA20 時不顯示 |
| 三線排列 | 今日 MA5 > MA10 > MA20 顯示「三線多排」，MA5 < MA10 < MA20 顯示「三線空排」，兩者都不是時不顯示。看的是當天的狀態，不是 E3、E5 的「形成當天」 |
| 漲跌幅 | 以 MIS 昨收 `y` 計算；回放沒有 MIS 資料，改用前一日收盤（同第 11 節） |
| 參數 | `settings.yaml` 新增 `market_index`：`ma`（月線，20）、`alignment_mas`（[5, 10, 20]）。不放 `rules.yaml`：改了 `rules.yaml` 會讓規則檔指紋改變，成績單會誤判規則有變更 |

**推播（第 11 節）**

在標題下方、多方之前，每個指數一行（例為 `scan --replay 2026-11-20`，收盤計算）：

```
【盤中選股】2026-11-20 13:10（暫定 K 棒，收盤前可能變動）
加權 36,033.29 ▼6.23%｜空頭｜月線之下 15.7%｜三線空排
櫃買 263.31 ▼7.72%｜空頭｜月線之下 22.1%｜三線空排

━━ 空方 ━━
…
```

- 指數另外發一個 MIS 請求（兩個指數一起查），在個股報價之後。交易日的判斷（7.2 第 2 步）與個股報價失敗的處理都不變；掃描大約多 3 秒（`request_interval_sec`）。
- 不影響觸發規則、趨勢與「✅ 符合進場」，不列入規則檔指紋，不寫入 `signals`。指數拿不到時 `scan` 照常推播，不會因此失敗或推送錯誤通知；底部提醒一行：
  - `⚠️ 大盤指數抓取失敗，未顯示`：MIS 請求重試後仍失敗。
  - `⚠️ 大盤指數沒有今天的報價，未顯示：櫃買`：資料日期不是今天，或 `z` 沒有值。
  - `⚠️ 大盤指數昨收不一致（資料未更新）：加權`：MIS `y` 與 `index_prices` 最後一筆收盤不同。照常顯示：趨勢與月線用的「昨日」會錯位，但漲跌幅以 MIS 計算，仍然正確。
- 回放：用 `index_prices` 當日的收盤 K 棒；當日沒有日 K 時不顯示，底部提醒 `⚠️ 大盤指數當日沒有日 K，未顯示：加權`。
- `--dry-run` 的內容相同，只是不推播、不寫入。

**資料庫（8.3）**

```sql
CREATE TABLE index_prices (         -- 大盤指數的日 K（update 寫入）
    code   TEXT NOT NULL,           -- TAIEX | TPEx
    date   TEXT NOT NULL,           -- YYYY-MM-DD
    open   REAL NOT NULL,
    high   REAL NOT NULL,
    low    REAL NOT NULL,
    close  REAL NOT NULL,
    PRIMARY KEY (code, date)
);
CREATE TABLE index_snapshots (      -- 推播時的指數報價與趨勢（scan 寫入，時機與交易同 7.2 第 7 步）
    run_id      INTEGER NOT NULL REFERENCES scan_runs (id),
    code        TEXT NOT NULL,      -- TAIEX | TPEx
    date        TEXT NOT NULL,      -- MIS 資料日期
    open        REAL,               -- 沒有值時為 NULL
    high        REAL,
    low         REAL,
    last        REAL,               -- 現值 z
    prev_close  REAL,               -- 昨收 y
    trend       TEXT NOT NULL,      -- bull | range | bear | unknown，以 13:10 的暫定 K 棒判斷
    PRIMARY KEY (run_id, code)
);
```

- 指數不放進 `daily_prices` 與 `quote_snapshots`：
  - 14:30 的 `rt-backfill` 與 `rt-check` 讀取 `daily_prices` 的全部代號（`REALTIME_PLAN.md` 7.2）。放進去的話，回補會去 Shioaji 查 `TAIEX` 的分 K。
  - 成績單的基準是當天 `quote_snapshots` 的全部代號（`RESEARCH_PLAN.md` 4.1）。放進去的話，指數會被算進基準。
  - 兩個指數的成交量單位也和個股不同。
- 指數的 MIS 原始資料列存在同一個壓縮檔（D46），放在另一個鍵 `index_records`。
- `update` 在個股之後更新指數，方式同 7.1：資料庫沒有該指數時回補 `backfill_days`，之後只補最後一筆的隔天到今天。每天多 2 次 FinMind 請求。失敗時的處理同個股（7.1 第 4 步）：中止、結束碼 1、推送錯誤通知；指數排在個股之後，所以個股已經寫入。

**成績單**：大盤一段，以及依大盤分組的累積統計，見 `RESEARCH_PLAN.md` 4.1 最後（R45）。

**實作項目**

1. 資料層（共用）：`index_prices`、`index_snapshots` 兩個資料表與讀寫方法；FinMind 新增查詢指數日 K 的方法，MIS 新增查詢指數報價的方法（沒有 `v`、`b`、`a`）。
2. `update`：個股更新完再更新兩個指數。
3. `scan`：查詢指數、合成暫定 K 棒，以共用的 `analysis/` 計算趨勢與均線（不另寫一套）；組成標題下方的兩行與底部的提醒；推播成功後寫入 `index_snapshots` 與壓縮檔。
4. 設定：`settings.yaml` 的 `market_index`，設定檔與程式一起合併（每個指令都會載入並驗證 `settings.yaml`，包含 14:30 的 `rt-backfill`）。
5. 成績單（研究程式）：`RESEARCH_PLAN.md` 4.1。
6. 測試：
   - 指數各種情況的顯示：資料不足、抓取失敗、日期不是今天、昨收不一致、回放。
   - 指數失敗時 `scan` 照常推播。
   - 寫入 `index_snapshots` 與訊號紀錄在同一個交易內。
   - `update` 的順序，以及指數失敗時的處理。
   - `daily_prices`、`quote_snapshots` 都不會出現指數。
   - 依賴方向的測試照舊。
   - 兩個虛擬環境（`.venv`、`.venv-realtime`）都要全數通過。
7. 文件：本文件 7.1、7.2、8.1、8.2、8.3、9.3、第 11、12、14 節；README；`RESEARCH_PLAN.md` 4.1、第 5 節。

**完成標準**

- 測試在兩個虛擬環境都全數通過。
- 回放的輸出與下列數字相同。這些數字是 2026-11-21 以 FinMind 的指數日 K 獨立算出的，供手算對照：
  - `scan --replay 2026-11-05 --dry-run`：加權 41,574.72 ▼3.20%｜盤整｜月線之下 10.9%｜三線空排；櫃買 321.47 ▼6.41%｜空頭｜月線之下 17.8%｜三線空排。
  - `--replay 2026-11-20`：加權 36,033.29 ▼6.23%｜空頭｜月線之下 15.7%｜三線空排；櫃買 263.31 ▼7.72%｜空頭｜月線之下 22.1%｜三線空排。
- 合併後的檢查：
  - 第一次 `update` 回補兩個指數。
  - 下一次 13:10 的推播有兩行指數，`index_snapshots` 寫入 2 筆；現值由使用者對照看盤軟體。
  - 當天 14:30 的 `rt-backfill` 照常執行（看 log）。
  - 下一份成績單有大盤一段。

**實作與驗證**（2026-11-21，分支 `market-index`）

- 程式：
  - 共用模組：`analysis/market_index.py`（趨勢沿用 `build_context`）、FinMind 的 `fetch_index_prices`、MIS 的 `fetch_index_quotes`、`data/db.py` 的兩個資料表、`notify/message.py`。
  - 每日系統：`update` 的 `update_indices`；`scan` 的 `read_market`、`intraday_market`、`replay_market`。指數在 `run()` 裡另外計算，個股的 `intraday_scan`、`replay_scan` 不變；任何例外都只會讓指數不顯示（防呆，同因子快照）。
  - 研究程式：成績單（`RESEARCH_PLAN.md` 4.1）。
- 測試：1,063 個在 `.venv`、`.venv-realtime` 都通過（原本 1,017 個，新增 46 個）。新增 MIS 的實際回應 `tests/fixtures/mis_index_20261120.json`（11/21 查詢）。
- 實際資料，在 worktree 的 `screener.db` 副本上執行（主資料夾只讀取）：
  - `update_indices`：回補 2025-11-21～2026-11-20，兩個指數各 241 根；`daily_prices` 沒有指數。
  - 回放 11/05、11/20：輸出與上方完成標準的數字完全相同，底部沒有提醒。
  - 真的 MIS（週六回傳 11/20 收盤），以 today = 11/20 跑盤中的計算：兩行與回放相同，昨收與資料庫一致。週六的 `scan --dry-run` 照常判定為非交易日，沒有查詢指數。
  - 成績單 11/16～11/20：大盤一段與「依大盤分組 持有 1 日」的四行，與 `RESEARCH_PLAN.md` 4.1 的示意相同；原有各段與 11/21 10:00 推播的內容相同。
  - 加上 M6 驗證段後，成績單拆成 2 則，在「依大盤分組 持有 5 日」之前拆開。
  - 明細 CSV 多 3 欄；這週 404 列都是收盤重算，因為還沒有推播時的紀錄。
- 合併後的檢查（2026-12-10 確認，看 log 與資料庫）：11/21 的 `update` 回補兩個指數各 241 根；11/23 起每次 13:10 推播都寫入 2 筆 `index_snapshots`；11/23 14:30 的 `rt-backfill` 照常執行，當天的 log 沒有錯誤；11/28 的成績單拆成 2 則，明細 CSV 有所屬指數、指數趨勢等欄位。現值與看盤軟體的對照由使用者自己看。

**與 M13 的關係**（2026-11-21 確認）

M13 目前在等回補完成（`REALTIME_PLAN.md` 7.2、L19），這段期間不在 `m13-intraday` 開發。這項改動不影響 M13，理由如下：

- 每天 14:30 的 `rt-backfill` 只讀取 `screener.db` 的 `daily_prices` 與 `listings`，兩者都不變，新的資料表不會被讀到。
- `update` 多 2 次 FinMind 請求，不用到 Shioaji 的流量。
- 改動不碰 `realtime/` 與 `realtime.yaml`、`daytrade.yaml`。

注意事項：

- 合併到 `main` 的時間要避開 13:10、14:30～回補結束（最多 2 小時）與 21:00～21:10。
- 在回補完成、M13 第二階段開始之前合併。`m13-intraday` 沒有新的 commit，屆時以 `git merge --ff-only main` 跟上即可，不會有衝突。如果兩邊同時修改，衝突會在本文件的版本列、第 12、14、16 節與 README。

**已知限制**

- 趨勢是短線的標籤，而且會落後。轉折點以收盤觸碰 MA5 確認，一路沒碰到 MA5 就不會轉向：加權 10/28～11/13 都是盤整，期間 11/02～11/06 跌了 12%。2015-07 以來平均一年改變約 27 次。所以同時顯示月線與三線排列。
- 13:10 的指數是暫定值，收盤前可能改變。
- 價格指數不含股利。除權息旺季時，指數的週漲跌會比還原後的觀察清單略低（成績單）。

### 14.4 盤中預估全日量（規格，2026-12-04）

13:10 的爆量改用預估全日量判斷（D63）。依據是 M13 的量能曲線研究（`REALTIME_PLAN.md` 7.2、`RESEARCH_PLAN.md` 第 8 節）：觀察清單 2020-06～2026-12 的 1 分 K，13:10 之前的累積量是全天量的 86%～89%（中位數）。

| 項目 | 內容 |
|---|---|
| 預估全日量 | MIS 的累積量 ÷ 比例。比例依前 `turnover_days`（20）根日 K 的平均成交值（收盤 × 量，不含今天）在觀察清單的排名分組（排名 ÷ 有資料的檔數，無條件進位到組，同研究），`ratios_pct` 依成交值由小到大：88.6%、87.6%、86.4% |
| 爆量 | 預估全日量 ≥ 昨日量 × `volume_ratio`（1.3 不變）。比較時以乘法計算：累積量 ≥ 昨日量 × `volume_ratio` × 比例 |
| 不預估 | 掃描時間（本機時間）離 `at` 超過 `max_gap_minutes` 分鐘：整次掃描都直接用累積量比較，log 記一行（例：手動在其他時間執行 `scan --dry-run`）。前 `turnover_days` 根日 K 不足的股票：該檔直接比較（E2 本身要 40 根，實際不受影響） |
| 顯示 | 推播只列規則名稱，不變。規則明細（log、訊號紀錄的 `detail`、成績單的明細 CSV）寫成「實體 4.2%，量比 1.45x（預估全日），突破 40 日高 123.5」；不預估時和原本相同 |
| 設定 | `rules.yaml` 的 `volume_estimate`（9.2），可以省略：省略時不預估，規則檔指紋和加入之前相同 |
| 不影響 | 回放（`scan --replay`）、訊號回測、交易回測、`analyze` 與成績單的收盤重算：都用日 K 的全天量。其他規則不看成交量。訊號紀錄與報價快照照樣保存 MIS 的累積量 |
| 邊界 | 比例是從研究結果抄進 `rules.yaml` 的數字，`scan` 不讀 `intraday.db` 與即時系統的設定（10.4） |

研究的結果（以收盤後的判斷為準，觀察段／驗證段）：

| 判斷方式 | 和收盤後相同 | 抓到收盤後爆量的比例 | 判斷爆量中收盤後也爆量 |
|---|---|---|---|
| 直接用 13:10 的累積量（原本） | 92.0%／92.1% | 73.2%／72.9% | 100%／100% |
| 用預估全日量 | 96.4%／96.6% | 91.0%／91.5% | 96.6%／96.7% |

**驗證（2026-12-04，在 worktree 執行，主資料夾的資料只讀取）**

- 測試 1,185 個，`.venv` 與 `.venv-realtime` 都通過（新增 31 個：設定與指紋、爆量的條件、E2 的明細、分組和研究的程式逐檔相同、`scan` 預估與不預估）。
- 用 11/03～12/04 的 24 次 13:10 報價快照（`data/snapshots/`）重跑盤中掃描，和收盤後的回放比較 E2：
  - 直接比較（原本）：8 個訊號，和當時實際推播、寫入訊號紀錄的 8 個完全相同；收盤後的 E2 有 9 個，少了 1 個。
  - 預估全日量：9 個，和收盤後的 9 個完全相同。多出的是 11/23 的 5457（「實體 14.5%，量比 1.34x（預估全日），突破 40 日高 25.1」；直接比較的量比約 1.19x），收盤後也觸發。沒有少掉的訊號。
  - 只有 24 天、9 個訊號，樣本很小；數字的依據是上面的研究。
- 合併後（2026-12-04 合併，2026-12-10 確認）：12/07 起每次 13:10 的 log 都有預估全日量的那一行（290 檔分 3 組，0 檔日 K 不足），訊號紀錄的規則檔指紋跟著改變；12/07～12/10 沒有 E2，規則明細的「（預估全日）」還沒在實際推播出現。

**已知限制**

- 比例是全部股日的中位數；個別股日的絕對誤差中位數約 4%，90% 分位約 12%～15%。處置股、漲跌停鎖死的股票，量的分布和一般日子不同。
- MIS 的資料時間可能比 13:10:00 晚幾秒，累積量多了這幾秒的成交（約全天量的 0.1%）。
- 比例不會自動更新：重跑 `rt-volume` 後要手動改 `rules.yaml`。
- 研究和 `scan` 一樣，用一般交易的量（1 分 K、MIS）和資料庫的昨日量（含零股、盤後定價、鉅額交易）比較，所以結果反映的就是實際的口徑（D21）。

---

## 15. 決策紀錄與待確認問題

### 15.1 已確認的決策

| # | 項目 | 決定 |
|---|---|---|
| D1 | 頭／底的取值 | 收盤價；收盤觸碰 MA5 當天往前推到上一個轉折點，取區間極值（4.1） |
| D2 | 原 E4「多頭回測五日線不破低後站回」 | 刪除 |
| D3 | 三線多排 | 只在形成當天觸發，不限趨勢 |
| D4 | 長紅門檻 | 實體 ≥ 昨收的 3% |
| D5 | 爆量倍數 | 1.5 倍（已由 D29 改為 1.3 倍） |
| D6 | 族群用途 | 只用於顯示與分類，不參與篩選 |
| D7 | 多頭跌破前底 | 改判為盤整（頭頭高、底底低） |
| D8 | 價格 | 未還原 |
| D9 | 波段雜訊過濾 | 不過濾 |
| D10 | 開發方式 | 使用 Claude 開發；`CLAUDE.md` 指向本文件 |
| D11 | 空頭突破前頭 | 改判為盤整（與 D7 對稱） |
| D12 | 分類方式 | 兩個維度：產業鏈位置（族群 › 子分類，一檔一個，以主要營收決定）＋題材標籤（一檔可多個）；Discord 依族群分組，每檔只列一次（9.1、第 11 節）。題材已由 D31 移除 |
| D13 | 轉折點起始條件 | 均線以完整歷史計算；區間第一根有 MA5 的 K 棒只決定初始狀態，從下一根開始判斷觸碰（4.1） |
| D14 | 盤中無成交或無報價的股票 | 不評估，在訊息底部彙總並列出代號（8.2） |
| D15 | 昨收的來源 | 規則一律用資料庫的前一日收盤；顯示的漲跌幅用 MIS 參考價 `y`（第 3、6、11 節） |
| D16 | 昨收不一致 | 警告列出代號，文字為「除權息或資料未更新」；規則照常評估，不中止（7.2） |
| D17 | `--replay` | 與 `--dry-run` 獨立；未加 `--dry-run` 時照常推播，標題標示「回放」（第 11、12 節） |
| D18 | 趨勢不限的規則 | `trends` 為空陣列時，「資料不足」的股票也會評估（5.3） |
| D19 | 次要實作細節 | 有子分類的族群必須寫到子分類（9.1）；單一族群超過 2000 字時在族群內再拆（第 11 節）；排程範例以 Windows 工作排程器為主（第 14 節） |
| D20 | 產業與題材的區分 | 嚴格依 D12：`industry` 依主要營收決定（同類產品合併計算），因題材列入的公司歸回實際產業，概念改以 `themes` 標註；題材清單待使用者確定後再標註（9.1）。題材已由 D31 移除，產業的判斷方法不變 |
| D21 | 爆量的成交量口徑 | 維持現狀：資料庫存 FinMind 的日成交量（含零股、盤後定價、鉅額交易），盤中直接與 MIS 的累積成交量（只含一般交易）比較，`volume_ratio` 維持 1.5（已由 D29 改為 1.3）。2026-10-30 實測收盤時資料庫比 MIS 多 11～24%（台積電 36,616 張對 29,562 張、環球晶 9,850 張對 8,913 張），會讓盤中判斷偏保守、程度因股而異。實際使用後依觸發頻率再調整（第 6 節、8.1） |
| D22 | 轉折點納入今日 | 趨勢以收盤後的觀點判斷：轉折點的計算區間包含今日 K 棒。盤中以 13:10 暫定 K 棒判斷，等於假設現價就是收盤價，收盤前可能改變；回放與 `analyze` 用當日收盤 K 棒。三種模式規則一致（4.1、4.2、第 6 節） |
| D23 | 歷史不足時的規則 | 規則需要的數值算不出來時，條件視為不成立：前高不足 `high_lookback_days` 根時 E2 不觸發、沒有 MA20 時不通過前置條件、昨日沒有 MA20 時三線多排不算形成當天（5.1） |
| D24 | 趨勢不輕易改變 | 趨勢只由轉折點與破位修正決定，跌破月線等其他 K 線條件、規則是否觸發都不改變趨勢；刪除原待確認 Q2（多頭跌破月線是否改判盤整）（4.2） |
| D25 | 三線多排不看 K 棒顏色 | E3 維持只看均線排列，不要求紅 K 或上漲（例：3321 同泰 2026-10-30 下跌 6.3% 仍形成多排而觸發）（5.3） |
| D26 | 空方觸發規則 | 新增 E4 空頭跌破五日線黑K、E5 三線空排，與 E1、E3 對稱；E5 不限趨勢。每條規則屬於多方或空方，前置條件只管同方向的規則：空方要求現價 < MA20，剛好等於月線時兩邊都不評估。訊息先列多方再列空方，各自依族群分組（5.1–5.3、第 11 節） |
| D27 | 盤整長黑破前低 | 新增空方規則 E6：盤整、長黑（實體 ≥ 昨收 3%）、現價 < 40 日低；與 E2 對稱，但不看成交量（第 3 節、5.3） |
| D28 | 盤中沒有成交價時的替代價 | 成交價為 `-` 且重新查詢後仍為 `-` 時，依序改用最佳買價、最佳賣價的第一檔，標註「價格為替代值」與替代來源；兩者都沒有才不評估。實測跌停鎖死時沒有買單（10/30 台達電、致茂等 7 檔），只用買價會漏掉最可能觸發空方規則的股票（8.2、第 11 節）。D47 起先用最後一筆成交 `trade.z`，買賣價只在兩者都沒有時使用 |
| D29 | 爆量倍數調降 | `volume_ratio` 由 1.5 改為 1.3，盤中與回放共用。理由：盤中量只到 13:10，且 MIS 不含零股、盤後定價、鉅額交易（10/30 收盤時為資料庫日成交量的 56%～99.7%，中位數 97.5%），1.5 倍偏嚴。以 2026-08-03～10-30 共 60 個交易日回放，E2 由 119 次增為 136 次（例：6805 富世達 09-23 量比 1.33、1815 富喬 10-19 量比 1.32）（第 3 節、9.2） |
| D30 | 盤後更新失敗時通知 | `update` 成功時仍不推播；失敗時推送錯誤通知到 Discord，與盤中掃描相同。未設定 webhook 時照常更新，只在 log 警告（7.1、第 11 節） |
| D31 | 移除題材標籤 | 刪除 `watchlist.yaml` 的 `themes` 與訊息中的 `#` 標籤。理由：題材只用於顯示、不參與篩選，一直沒有標到任何股票上，而題材輪動快，維護標註的成本高於價值。觀察清單仍保留 `themes` 欄位時載入會報錯（未知的欄位），不會被默默忽略（第 2 節、9.1、第 11 節） |
| D32 | 訊號回測的定義 | 先做訊號回測，交易回測等停損停利規則定義後再做。期間 2021-01 起（日 K 由 2020-06 回補）；當日收盤進場；持有 1、3、5、10、20 日；報酬還原權息、訊號仍用未還原價；基準為同日觀察清單等權平均；成本列未扣與扣除兩種；用目前清單；2025-01-01 前後分觀察段與驗證段；全部與去重（5 日）並列；漲跌停收盤者另列；空方報酬取負號、不計券源成本（14.1） |
| D33 | 還原價的計算方式 | 沿用 Taiwan-Quant-Research 的 `ingestion/adjustment.py`：後還原、事件當天不折算、同日事件合併、休市日順延、不四捨五入；除權息用證交所公式，減資與面額變更用官方公告的前後價。程式與測試移植到本專案，不跨專案引用（14.2） |
| D34 | 未還原價造成的假訊號 | 回測的訊號仍用未還原價，與每日推播一致；計算區間內有 ≥ 3% 跳空事件的訊號標記並另列；另以還原價重算規則作為對照，看到數字後再決定是否修改 D8（8.3、14.1） |
| D35 | 回測的規則來源 | `backtest` 可用 `--rules-file` 指定另一份規則檔（預設 `rules.yaml`），避免為了回測修改每日推播的設定；可用 `--rules` 只跑指定規則（14.1） |
| D36 | 回測的圖表報表 | 除了終端摘要與 CSV，另以 Plotly 產生 HTML 報表：總覽熱圖、觀察段 vs 驗證段、累積超額報酬曲線、最大有利／不利幅度散佈圖。新增依賴 plotly，理由：圖表可互動（看數字、縮放、開關系列），全部以 Python 產生，不需要另外維護 JavaScript；報表是靜態檔案，不違反「不做網頁介面」（第 2 節、13、14.1） |
| D37 | 除權息以官方前後價格為優先 | 還原時，有官方除權息結果（`TaiwanStockDividendResult`）的日子以官方的「參考價 / 除權息前收盤」為因子，沒有時才以股利金額代入公式。理由：股利資料沒有現金增資除權（前 103 檔就有 37 筆），且同日另有現金增資時以金額計算會有誤差；與 D33 原專案「官方已算好的價格不自行推導」的原則一致（14.2） |
| D38 | 排除掛牌前的興櫃期間 | FinMind 的日 K 包含部分股票掛牌前的興櫃交易（沒有漲跌幅限制、開盤價不正確）。以證交所 ISIN 清單的上市日／上櫃日為準，掛牌後第六個交易日之前不產生訊號、也不列入基準（新掛牌前五日同樣沒有漲跌幅限制）；K 棒仍用於計算均線與轉折點。上櫃轉上市的股票，轉市前的期間也會被排除（14.1、14.2） |
| D39 | 昨日成交量為 0 張時的爆量 | 視為不成立：算不出量比，與 D23「算不出來就不成立」一致。原本「今日量 ≥ 0 × 1.3」會成立，但量比無法顯示，整次掃描因此中止。成交不到 500 股會四捨五入成 0 張，目前只出現在掛牌前的興櫃期間（8.1），新加入剛掛牌的股票時才可能遇到（第 3 節） |
| D40 | 盤中重新查詢成交價失敗 | 第一次查詢成功、重新查詢成交價為 `-` 的股票卻失敗（重試後仍失敗）時，不中止掃描：記錄警告，沿用第一次的報價並改用替代價（D28）。理由：重新查詢只是為了取得更好的價格，失敗時整次掃描改推錯誤通知，損失比使用替代價大（7.2、8.2） |
| D41 | 回測時除權息資料過期 | 事件資料（`events`）沒有涵蓋到某些股票最新的日 K 時，終端摘要與 log 提醒先執行 `events`，但照常回測，不中止。理由：過期幾天通常影響很小，硬性中止會讓回測變麻煩；但不提醒的話，新的除權息會被當成下跌，報酬與漲跌停、跳空標記都會出錯，且沒有任何跡象（14.1） |
| D42 | 量化研究在本專案延續 | 不另外維護研究專案：研究功能（M7 起）在本專案進行，規劃另立 `RESEARCH_PLAN.md`，並以 10.4 的邊界規則與每日系統隔開。理由：研究需要的資料層、還原權息、回測與推播都已在本專案；先前的 Taiwan-Quant-Research 停在 Phase 1，沒有可用的成果，同時維護兩個專案的總複雜度更高；邊界清楚時，日後研究變大仍可拆成獨立專案（第 1、2 節、10.4） |
| D43 | 研究的定期報告推播到另一個頻道 | 研究的定期報告（M7 週報、M9 因子月報、M10 模擬組合月報）推播到另一個 Discord 頻道，`.env` 新增 `DISCORD_RESEARCH_WEBHOOK_URL`；每日選股的頻道只放盤中訊號與錯誤通知。第 2 節的非目標由「盤後結果推播」改為「每日選股的盤後推播」。理由：每日訊號與研究報告分開，研究推播失敗也不影響每日推播（第 2 節、9.4、10.4） |
| D44 | 既有不符合邊界的修正時機 | 10.4 列出的三個地方（`settings.yaml` 的研究設定、plotly 列在主要依賴、CLI 直接匯入 `events`）在 M7 開始時一併修正，不另開分支（10.4） |
| D45 | M7 訊號紀錄的對象 | 只記錄實際推播的盤中掃描（`scan`），`--dry-run` 與 `--replay` 不記錄：紀錄等於使用者實際收到的訊號，手動測試不會混進去。同一天推播多次時每次都記錄，成績單只用當天第一次（`RESEARCH_PLAN.md` 4.1） |
| D46 | M7 報價快照的儲存 | 每次記錄的掃描保存 MIS 回傳的全部股票：解析後的欄位存入 `screener.db`，原始資料（每檔約 40 個欄位，含五檔價量）另存每天一個壓縮檔，不放進資料庫，讓資料庫保持精簡（`RESEARCH_PLAN.md` 4.1） |
| D47 | 盤中現價的來源 | 現價依序取 MIS 的 `z`、最後一筆成交 `trade.z`、最佳買價、最佳賣價；`trade.z` 是實際成交價，不標註替代值，只有用到買賣價時才標註。理由：盤中實測（2026-11-02 13:10）`z` 只代表最近一次更新有沒有成交，290 檔中 265 檔為 `-`，重新查詢後仍有 255 檔改用買價（例：聯發科買價 3990、最後成交 4010），與看盤軟體的「成交價」意義不同（第 6 節、7.2、8.2、D28） |
| D48 | 買賣價的檔位 | 最佳買價、最佳賣價取第一個有價格的檔位，不是固定取第一檔。理由：盤中鎖死時第一檔的價格是 `0.0000`（2026-11-03～06 實測 94 檔次），第二檔才是實際價格；原本把它視為沒有值，成交價也拿不到時，跌停鎖死的股票會因為沒有替代價而不評估，與 D28 的目的相反。實際上只有 `z`、`trade.z` 都沒有值才用得到，這幾天 0 次，結果不受影響。已記錄的快照不回填，原始資料另存在壓縮檔（8.2） |
| D49 | 觸發規則與進場規則的名詞 | 原本的「進場規則」（E1–E6）改稱「觸發規則」：它們只篩出值得看的候選，不等於實際進場；「進場規則」保留給日後交易回測要定義的規則（5.5）。程式同步改名：`TriggerRule`、`rules/trigger/`、`rules.yaml` 的 `trigger_rules`。「進場價」「13:10 進場」是統計用的假設，維持原名。規則檔指紋沿用改名前的欄位名稱計算，改名不會讓成績單誤判規則有變更。規則內容與訊號都沒有改變（第 2 節、5.1–5.3、5.5、9.2、10.1、10.2、第 12 節） |
| D50 | 多方進場規則 | 多頭趨勢、當天觸發 E1、現價 > 昨日最高價、今日 MA5 > 昨日 MA5，收盤進場；收在漲停視為不成交；持有中不重複進場。不包含已在五日線上方的續漲：續漲也算時每天 13.7 檔、超過一半在前 5 日內出現過、距 MA5 中位 3.63%；只算 E1 當天時每天 4.0 檔、2.27%；觀察段超額都接近 0，所以依檔數與不追高來選。盤整趨勢先不做：使用者的經驗是盤整突破的股票通常在尾盤前已漲停，買不到；E2 有 40.7% 收漲停。挑選順序、同時最多幾檔與部位大小先不定（5.5） |
| D51 | 多方出場規則 | 只看收盤：現價 < MA5，或進場後第 5 個交易日，以收盤價賣出；不設固定百分比的停損與停利；收盤跌停賣不掉時順延。比較 41 種組合，5 天上限下的平均報酬都接近 0，差距在誤差內，所以依虧損控制與持有時間來選：這個組合在 5 天上限下賺賠比最高、最差 5% 的虧損幾乎最小、持有也較短，又和「站上五日線進場」同一套邏輯；代價是勝率約三分之一。固定停利只會少賺，不採用（5.4；`RESEARCH_PLAN.md` 第 8 節） |
| D52 | 先不做盤中即時監測（已由 D59 取代） | 專案先以短線、收盤進出為主，延伸功能之後再看。使用者考慮過以盤中監測買到漲停前的股票（案例：2486 一詮 2026-01-23，跳空且早盤量超過昨量時以 100 元買進，早盤就漲停），也討論過先記錄早盤快照；因此先不做。只看價格的盤中進場在歷史上沒有優勢，早盤量則需要盤中資料才能驗證，FinMind 逐檔的分 K 與 tick 都要付費（第 2 節；`RESEARCH_PLAN.md` 第 8 節） |
| D53 | 手續費折扣 | `backtest.yaml` 的 `commission_discount` 由 1（不打折）改為 0.28，為使用者實際的折扣；來回成本由 0.585% 變成約 0.38%。第 14.1 節第一次回測與 `RESEARCH_PLAN.md` 第 8 節較早的紀錄維持當時的 0.585%（14.1） |
| D54 | 推播標示符合進場 | 使用者決定把進場規則接到每日推播：符合 5.5 的股票在訊息中標示「✅ 符合進場」，其他內容不變。現價已等於漲停價時不標示（D50 視為不成交）。進場規則放在 `rules.yaml` 的 `entry_rules`，只影響標示、不影響訊號，所以不列入規則檔指紋，成績單不會誤判規則有變更。標示不寫入訊號紀錄（D45 的資料表不變）。漲跌停價的計算由 `backtest/market.py` 移到共用的 `analysis/market.py`：每日系統現在也用到，且不可匯入研究程式（10.4 規則 1、2）。出場提醒要知道實際持股，不在這次範圍（5.5、第 11 節） |
| D55 | 空方的進出場先不做 | 專案先以多方為主。多方規則的反向版本測過：平均報酬與超額都接近 0，連續漲停時回補不到（最差一筆 −71.08%，4989 榮科 2025-10），融券手續費、券源與強制回補也都還沒有計入。E4–E6 照常推播當作觀察，不標示符合進場。之後要做空，先取得融券與券源資料，並定好連續漲停時的風險上限（5.5；`RESEARCH_PLAN.md` 第 8 節） |
| D56 | 交易回測與出場規則的實作 | 新增研究指令 `trade-backtest`，照 5.4、5.5 模擬 30 萬元的帳戶，帳戶設定見 `RESEARCH_PLAN.md` R6。出場規則實作為 `below_ma_exit`、`max_hold_exit`（`rules.yaml` 的 `exit_rules`），只有交易回測使用，每日的 `scan`、`update` 不呼叫、也不推播；出場規則不列入規則檔指紋，成績單不會誤判規則有變更。收在漲跌停的判斷與 14.1 相同，以「等於」漲跌停價判斷（14.2 的參考價疑點日不會誤判）。讀取歷史資料的程式由訊號回測與交易回測共用（10.4、第 12 節；`RESEARCH_PLAN.md` 4.2） |
| D57 | 每日系統唯讀一份因子快照 | 放寬 10.4 規則 3「每日系統不讀研究輸出」，只開放一個例外：研究端每週產生一份小的快照檔（`rev_yoy` 的數值與排名，`RESEARCH_PLAN.md` 4.7），`scan` 只讀這個檔案。依賴仍然單向：讀取的程式在共用模組，不匯入研究程式（規則 1）；快照的路徑與過期天數放 `settings.yaml`。快照檔不存在、格式錯誤或超過 10 天沒有更新時不顯示，推播照常，`scan` 不會因為快照而失敗。其餘不變：研究不寫入 `screener.db`，`market.db` 與 `data/research/` 每日系統仍不讀取。理由：營收年增要用全市場的月營收排名，每日系統不能讀 `market.db`；只讀一份格式固定的小檔，研究程式怎麼改都不影響 `scan`（2026-11-10 確認）（10.4） |
| D58 | 推播顯示營收年增 | 推播的每檔股票（多方、空方）多一欄 `rev_yoy` 的數值與百分位，例：「營收年增 +55%（前 18%）」；百分位的範圍是全部上市櫃普通股，不是研究的當月股票池；底部一行註明營收月份與快照日期。只顯示：不影響觸發規則、趨勢與「✅ 符合進場」，不列入規則檔指紋，不寫入訊號紀錄（同 D54）。只顯示 `rev_yoy`，因為 M9 只有它的 IC 與分組報酬兩段都一致；它只是參考，不是驗證過的選股依據，要不要成為篩選規則等研究結果（`RESEARCH_PLAN.md` R39）。細節（回放不顯示、晚公告的公司不顯示、快照異常時底部提醒等）見 `RESEARCH_PLAN.md` 4.7、R42（2026-11-10 確認）（第 11 節） |
| D59 | 盤中即時系統 | M12 起規劃盤中即時系統，另立 `REALTIME_PLAN.md`（即時系統內部的決定以 L 編號記錄在該文件），取代 D52。理由：使用者已開立永豐金證券的帳戶，Shioaji 免費提供即時報價與 2020-03 起的歷史分 K，D52「分 K 與 tick 都要付費」的限制不再存在。範圍：使用者自己的當沖規則（以 3 分 K 的 3MA、5 分 K 的 5MA、均價線、VP 為主，規則之後設計）與本機的看盤網頁；自動下單仍不做，是否要做由使用者決定（`REALTIME_PLAN.md` M16）。13:10 的 `scan`、21:00 的 `update` 與推播內容都不變，`scan` 繼續用 MIS；邊界見 10.4 與 `REALTIME_PLAN.md` 4.2；盤中資料研究（M13）也寫在 `REALTIME_PLAN.md`（2026-11-18 確認）（第 0、1.2、2、10.4、12、14 節） |
| D60 | 大盤指數只用於顯示 | 使用者同意照建議（2026-11-21）：13:10 推播的標題下方顯示加權、櫃買指數，內容為現值、漲跌、趨勢（4.1、4.2）、相對月線的位置與三線排列；成績單另列大盤一段，累積統計依訊號當天所屬市場的指數趨勢分組（`RESEARCH_PLAN.md` R45）。只用於顯示：不影響觸發規則、趨勢與「✅ 符合進場」；不列入規則檔指紋，所以均線天數放 `settings.yaml`、不放 `rules.yaml`；拿不到指數時 `scan` 照常推播。不做成篩選規則的理由：觀察段的試算中，大盤趨勢預測不了大盤之後 5 日、20 日的漲跌，訊號依大盤分組也沒有一致的差距（`RESEARCH_PLAN.md` 第 8 節，2026-11-21）。資料：歷史日 K 由 `update` 向 FinMind 查詢，盤中用 MIS；存在 `screener.db` 的 `index_prices`、`index_snapshots`。不放 `daily_prices`，因為 `rt-backfill` 會查它的全部代號；不放 `quote_snapshots`，因為它是成績單的基準。實作前的 4 個細節都採用建議（2026-11-21 確認）：依大盤分組的累積統計列 1 日與 5 日；`update` 抓指數失敗時同個股，中止並通知；指數的昨收不一致時照常顯示並提醒；成績單的週漲跌用價格指數（14.3） |
| D61 | 顯示的四捨五入 | 推播、規則明細與 `analyze` 顯示的數字一律四捨五入（尾數 5 進位，負數往遠離 0 的方向）。起因：2026-11-23 13:10 推播的 6233 旺玖三線空排，明細顯示「MA10 30.18 < MA20 30.45」：MA10 30.175 進位、MA20 30.455 卻捨去，因為 Python 依二進位的實際值取捨。只改顯示：觸發判斷本來就用消除浮點誤差後的精確值（10.3），規則與規則檔指紋都不變；已寫入 `signals` 的明細不回頭修改（2026-11-23 確認）（10.3） |
| D62 | 觀察清單、規則檔有錯時也通知 | CLI 先只載入 `settings.yaml`，設定好 log 與 Discord 之後，才載入 `watchlist.yaml`、`rules.yaml`：這兩個檔案有錯時寫入 log 並推送錯誤通知（`scan`、`update` 等原本會推送錯誤通知的指令），結束碼仍為 2。原本三個檔案一起載入，任何一個有錯都只印在終端；排程執行時終端的輸出沒有人看得到，13:10 會沒有推播、沒有通知、也沒有 log，看起來和休市一樣，而 `watchlist.yaml` 是最常修改的設定檔。`settings.yaml` 本身有錯時仍只印在終端：log 的位置與 Discord 的請求設定都在這個檔案，不在程式中另寫一套預設值（第 13 節）。修改設定檔後先跑一次 `scan --replay <最近的交易日> --dry-run` 確認能載入（2026-11-26 確認）（7.2） |
| D63 | 盤中爆量改用預估全日量 | 使用者同意照建議（2026-12-04，M13 的研究之後）：13:10 的爆量（E2）以預估全日量判斷，預估全日量 = MIS 累積量 ÷ 13:10 的比例。比例依前 20 個交易日的平均成交值（收盤 × 量）在觀察清單的排名分三組，取 M13 研究觀察段的中位數 88.6%、87.6%、86.4%（成交值由小到大，`RESEARCH_PLAN.md` 第 8 節）；`volume_ratio` 維持 1.3。設定放 `rules.yaml` 的 `volume_estimate`：盤中的判斷確實改變，規則檔指紋跟著改變，成績單的「盤中 vs 收盤」會標註期間內規則有變更。規則明細寫成「量比 1.45x（預估全日）」。掃描時間離 13:10 超過 10 分鐘、或日 K 不足 20 根時不預估，照原本直接比較。回放、訊號回測、交易回測與成績單的收盤重算用日 K 的全天量，不變。代價：判斷爆量的股票中約 3.4% 收盤後並未爆量（第 6 節、14.4） |

### 15.2 待確認

目前沒有。實作中發現定義不足時，新增到此處並詢問使用者。

大盤指數（14.3）實作前的 4 個細節已確認，都採用建議（D60，2026-11-21）。

---

## 16. 變更紀錄

- v0.49（2026-12-10）：狀態更新。大盤指數（D60）合併後的檢查都通過，改為完成（14.3、第 14 節）；預估全日量（D63）12/07 起每天執行，還沒有出現 E2（14.4、第 14 節）。觀察清單新增資安、系統整合兩個族群，大世科、晉泰由伺服器移入（290 → 312 檔，只改 `watchlist.yaml`；文中以 290 檔記錄的實測數字維持當時的值）。程式、規則、設定值與推播格式都沒有改變。
- v0.48（2026-12-04）：新增 D63：13:10 的爆量改用預估全日量（第 3、6 節、5.3 E2、7.2、9.2 的 `volume_estimate`、14.4）。比例來自 M13 的量能曲線研究（`RESEARCH_PLAN.md` 第 8 節）。回放、回測與成績單的收盤重算不變；規則檔指紋改變。實作：`analysis/volume_estimate.py`（第 12 節）、`StockContext.volume_estimate_ratio`、`rules/conditions.py` 的爆量與量比、`intraday_scan` 的分組；24 次 13:10 快照的重跑結果在 14.4。
- v0.47（2026-12-04）：第 14 節 M13 完成（`REALTIME_PLAN.md` v0.9）；排程 `stock-screener-rt-backfill` 補完後保留（L19，使用者決定）。程式、規則、設定與推播內容都沒有改變。
- v0.46（2026-12-04）：M13 第二階段（`REALTIME_PLAN.md` v0.8、7.2 第 5～7 點）：即時系統的指令新增 `rt-backtest`（當沖回測）、`rt-volume`（D52 的早盤量與量能曲線），`realtime/` 新增 `exclusions.py`、`lines.py`、`daydata.py`、`stockdays.py`、`rules/`、`simulate.py`、`volume_study.py`（第 12 節、10.4 的即時系統邊界與測試）。共用的 `data/db.py` 的 `SqlitePriceStore` 加上 `readonly=True`：以唯讀開啟既有的 `screener.db`（不建立、不建表），供即時系統讀日 K 與除權息、減資；每日系統的用法不變。每日的 `scan`、`update`、規則、設定與推播內容都沒有改變。
- v0.45（2026-12-04）：第 14 節 M13 的狀態：全面回補完成、全面品質檢查完成（`REALTIME_PLAN.md` v0.7、7.2 的結果，L26、L27）。暫時的排程 `stock-screener-rt-backfill` 留到 M13 第二次合併後刪除。程式、規則、設定與推播內容都沒有改變。
- v0.44（2026-11-26）：新增 D62：`watchlist.yaml`、`rules.yaml` 有錯時寫入 log 並推送錯誤通知；CLI 先載入 `settings.yaml`，只有它本身有錯時才只印在終端（7.2 第 8 步）。`config.py` 的 `load_settings` 改為公開，`load_config` 可傳入已載入的 settings。規則、設定值與推播內容都沒有改變。
- v0.43（2026-11-23）：顯示的數字一律四捨五入（10.3、D61）。`formatting.py` 新增 `round_half_up`，推播的價格、漲跌幅、相對月線、營收年增，規則明細（均線、前高、前低、實體、量比）與 `analyze` 都改用它；原本尾數 5 依二進位的實際值取捨，例：6233 旺玖 11/23 的 MA20 30.455 顯示成 30.45。觸發規則、趨勢、進場標示與規則檔指紋都沒有改變。
- v0.42（2026-11-21）：大盤指數的顯示實作完成（14.3 的實作與驗證、D60）。`update` 在個股之後更新加權、櫃買指數的日 K（7.1 第 6 步）；`scan` 在標題下方顯示兩個指數，推播成功後記錄推播時的指數（7.2 第 6、7 步、第 11 節）；FinMind 與 MIS 的指數實測（8.1、8.2）；`screener.db` 新增 `index_prices`、`index_snapshots`（8.3、10.4）；`settings.yaml` 新增 `market_index`（9.3）；第 12、14 節。觸發規則、趨勢、進場標示與規則檔指紋都沒有改變。
- v0.41（2026-11-21）：大盤指數的顯示（規格，14.3）。新增 D60：推播顯示加權、櫃買指數的現值、漲跌、趨勢、月線與三線排列；成績單另列大盤一段，以及依大盤分組的累積統計（`RESEARCH_PLAN.md` v0.19、R45）。只用於顯示，不成為篩選規則。實作前的 4 個細節（持有天數、`update` 失敗、昨收不一致、價格指數）都採用建議，記在 D60；第 14 節與版本列同步修改。尚未實作：程式、規則、設定與推播內容都沒有改變。
- v0.40（2026-11-20）：M13 的回補與品質檢查（`REALTIME_PLAN.md` v0.6、7.2）：即時系統的指令新增 `rt-backfill`、`rt-check` 與 `realtime/intraday.py`、`backfill.py`、`quality.py`（第 12 節、10.4 的即時系統邊界與測試）；第 14 節加上回補期間的暫時排程。回補從 2020-06-01 或上市櫃日起，上市櫃前的興櫃交易（D38）不回補（`REALTIME_PLAN.md` L25）。每日的 `scan`、`update`、規則、設定與推播內容都沒有改變。
- v0.39（2026-11-19）：M12 完成（`REALTIME_PLAN.md` v0.4、7.1）：錄製日的實測全部有結果，錄製的即時成交組的 1 分 K 和 Shioaji 的歷史分 K 290 檔全部相同，K 棒與四條線和台股大學堂一致（含盤中的即時均線）。第 14 節與開頭的狀態。每日的 `scan`、`update`、規則、設定與推播內容都沒有改變。
- v0.38（2026-11-18）：M12 Shioaji 接入與實測（`REALTIME_PLAN.md` v0.3、7.1）。新增即時系統的指令 `rt-probe`、`rt-record`、`rt-bars` 與 `src/screener/realtime/`、`config/realtime.yaml`、`config/daytrade.yaml`、選用依賴群組 `realtime`（shioaji，只裝在 `.venv-realtime`）；`.env` 新增 `SHIOAJI_API_KEY`、`SHIOAJI_SECRET_KEY`（9.4）；10.4 的即時系統邊界補上虛擬環境與測試；第 12、13、14 節同步修改。每日的 `scan`、`update`、規則、設定與推播內容都沒有改變。
- v0.37（2026-11-18）：新增 D59：M12 起規劃盤中即時系統，另立 `REALTIME_PLAN.md`，取代 D52「先不做盤中即時監測」。版本列、第 0 節閱讀指引、1.2、第 2 節範圍與非目標、10.4 新增即時系統的邊界、第 12 節專案結構、第 14 節里程碑（M12–M16）同步修改；`CLAUDE.md`、`RESEARCH_PLAN.md`（v0.18）與 README 加上新文件的指引。程式、規則、設定值與推播內容都沒有改變。
- v0.36（2026-11-14）：完整檢查 M0–M11 後的文件更正。5.5 的標題改為「用於推播標示與交易回測」（交易回測已在 v0.29 完成）；9.3 與第 12 節的 `backtest.yaml` 補上也會讀取的 `factor-report`、`portfolio-backtest`、`portfolio-track`（驗證段起點與交易成本），README 與 `backtest.yaml` 的註解同步修改。程式、規則、設定值與推播內容都沒有改變。
- v0.35（2026-11-14）：M10 完成（`RESEARCH_PLAN.md` 4.6）：模擬組合產生第一份名單。研究的基本面因子修正取樣的沿用（`RESEARCH_PLAN.md` R44），只改研究程式；每日的 `scan`、`update`、推播內容與規則都沒有改變。版本列的狀態與第 14 節。
- v0.34（2026-11-11）：M11 完成（`RESEARCH_PLAN.md` 4.7）：11/11 13:10 第一次正式推播顯示營收年增；版本列的狀態與第 14 節。規則、設定與推播內容都沒有改變。
- v0.33（2026-11-10）：M11 回饋到每日選股（`RESEARCH_PLAN.md` 4.7、R39–R42）。新增 D57：每日系統唯讀一份因子快照（`data/factor_snapshot.csv`），10.4 規則 3 的唯一例外；D58：推播的每檔股票顯示營收年增與百分位，不影響訊號。`scan` 推播前讀取快照（7.2 第 6 步、第 11 節）；`settings.yaml` 新增 `factor_snapshot`（9.3）；新增研究指令 `factor-snapshot` 與排程 `stock-screener-snapshot`（10.4、第 12、14 節）；`trade-backtest` 新增因子挑選（`backtest.yaml` 的 `trade.factor_picks`，9.3），結果沒有一致的改善，使用者決定因子不成為篩選規則（`RESEARCH_PLAN.md` R43）；第 2 節範圍。觸發規則、趨勢、符合進場、訊號紀錄與規則檔指紋都沒有改變。
- v0.32（2026-11-09）：M10 組合回測與模擬組合（`RESEARCH_PLAN.md` 4.6、R30–R37）：新增研究指令 `portfolio-backtest`、`portfolio-track`（10.4、第 12 節）；`research.yaml` 新增 `portfolio` 區塊（9.3、9.5）；排程新增 `stock-screener-portfolio`（第 14 節）。每日的 `scan`、`update` 與推播內容都沒有改變，`rules.yaml` 不動。
- v0.31（2026-11-08）：M9 單因子研究（`RESEARCH_PLAN.md` 4.4、4.5、R17–R29）：新增研究指令 `factor-report`（10.4、第 12 節）；`research.yaml` 的 `market` 新增 `mops`、`revenue_available_day`、`revenue_settle_days`，新增 `factors` 區塊（9.5）；`market-update` 併入月營收、本益比與發行股數的抓取。每日的 `scan`、`update` 與推播內容都沒有改變。
- v0.30（2026-11-08）：M8 全市場資料（`RESEARCH_PLAN.md` 4.3、R11–R16）：新增研究指令 `market-update`、`market-check` 與 `backtest`、`trade-backtest` 的 `--universe market`（10.4、第 12 節）；`research.yaml` 新增 `market` 區塊（9.3、9.5）；排程新增 `stock-screener-market`（第 14 節）。每日的 `scan`、`update` 與推播內容都沒有改變。
- v0.29（2026-11-07）：新增 D56：交易回測（`trade-backtest`，`RESEARCH_PLAN.md` 4.2）與出場規則 `below_ma_exit`、`max_hold_exit`（5.4、9.2、10.1、10.2），出場規則不列入規則檔指紋；`backtest.yaml` 新增 `trade` 區塊（9.3）；第 0、2、12、14 節與 10.4 的指令同步修改。每日的 `scan`、`update`、推播內容與訊號都沒有改變。
- v0.28（2026-11-07）：新增 D55：空方的進出場先不做，專案先以多方為主（5.5）；測試結果見 `RESEARCH_PLAN.md` 第 8 節。規則、訊號與推播內容都沒有改變。
- v0.27（2026-11-07）：新增 D54：符合進場規則的股票在推播標示「✅ 符合進場」（5.1、5.5、第 11 節）；新增進場規則 `bull_ma5_entry` 與 `EntryRule`、`rules.yaml` 的 `entry_rules`（9.2、10.1、10.2），不列入規則檔指紋；第 3 節新增「MA*n* 上揚」「過昨高」；`market.py` 移到 `analysis/`（第 12 節）。觸發規則、訊號與訊號紀錄都沒有改變。
- v0.26（2026-11-07）：定義多方的進場規則（D50，5.5）與出場規則（D51，5.4），尚未實作，每日的 `scan`、`update` 與推播內容不變；新增 D52：先不做盤中即時監測；D53：手續費改為使用者實際的 2.8 折（`backtest.yaml`、14.1）。第 0 節、第 2 節、第 14 節同步修改；比較與驗證結果見 `RESEARCH_PLAN.md` 第 8 節。
- v0.25（2026-11-07）：新增 D49：原本的「進場規則」改稱「觸發規則」，新增 5.5 說明「進場規則」保留給日後的交易回測；程式與 `rules.yaml` 同步改名（第 2 節、5.1–5.5、8.3、9.2、10.1、10.2、第 12 節、14.1、第 14 節）。第 16 節的舊紀錄維持原本的用詞；規則內容與訊號都沒有改變。
- v0.24（2026-11-07）：M4、M7 完成（第 14 節；M7 的驗證見 `RESEARCH_PLAN.md` 4.1）。新增 D48：買賣價取第一個有價格的檔位，盤中鎖死時第一檔為 `0.0000`（8.2）；8.2 補上參考價 `y` 已取到升降單位。
- v0.23（2026-11-02）：M7 實作（`RESEARCH_PLAN.md` 4.1）。盤中掃描推播成功後寫入執行紀錄、訊號與報價快照，MIS 原始資料另存壓縮檔（7.2 第 7 步、8.3 新增 `scan_runs`、`signals`、`quote_snapshots`）；`settings.yaml` 新增 `snapshot_dir`（9.3）。修正 10.4 列出的三個不符合邊界的地方（D44）：研究設定移到新的 `research.yaml`（9.5）、plotly 移到選用依賴群組 `research`、研究指令執行時才匯入，並以測試確認依賴方向。新增研究指令 `signal-report` 與排程 `stock-screener-weekly`（10.4、第 12、14 節）；`.env` 的 `DISCORD_RESEARCH_WEBHOOK_URL` 開始使用（9.4）。第 13 節的套件說明同步修改。
- v0.22（2026-11-02）：M7 規劃（`RESEARCH_PLAN.md` 4.1）。新增 D45：只記錄實際推播的盤中掃描；D46：報價快照的原始資料另存壓縮檔。第 14 節里程碑的狀態同步修改；盤中 job、資料表、設定與專案結構的章節在 M7 實作時更新。
- v0.21（2026-11-02）：第一次盤中實測（2026-11-02 13:10）。新增 D47：現價先用 MIS 的 `z`，為 `-` 時用最後一筆成交 `trade.z`，再用買賣價（第 6 節、7.2、8.2、D28）；記錄實測結果與頻率限制（8.2）；M5 完成，M4 待 2026-11-03 再確認（第 14 節）。
- v0.20（2026-11-02）：新增 D42：量化研究在本專案延續，規劃另立 `RESEARCH_PLAN.md`；D43：研究的定期報告推播到另一個 Discord 頻道；D44：既有不符合邊界的地方在 M7 開始時修正。新增 10.4 每日系統與研究功能的邊界，並列出既有不符合的地方；第 0 節閱讀指引、1.2、第 2 節範圍與非目標、9.4 `.env`、第 12 節專案結構、第 13 節開發準則、第 14 節里程碑（M7–M11）同步修改。
- v0.19（2026-11-02）：新增 D41：回測時除權息資料沒有涵蓋到最新的日 K 時提醒先執行 `events`，照常回測（14.1）。
- v0.18（2026-11-01）：完整檢查 M0–M6 後的修正。新增 D39：昨日成交量為 0 張時爆量不成立（第 3 節）；D40：盤中重新查詢成交價失敗時沿用第一次的報價（7.2、8.2）。回應傳到一半連線中斷時也重試（9.3）；`events` 的重查天數、交叉驗證門檻與股利查詢的放寬天數改由 `settings.yaml` 設定（9.3、14.2）；回測遇到資料庫沒有日 K 的股票時不列入、不在證交所清單的股票照常回測並警告（14.1）。8.1 更正興櫃資料的描述（數量、全部在掛牌前、規則也用到最低價）；14.2 記錄 6 筆官方除權息結果與當日漲跌停不符的疑點及影響。
- v0.17（2026-11-01）：M6 完成。第一次回測結果與手算驗證（14.1）；交叉驗證改為全清單 290 檔的數字（14.2）；`events` 當天已查過的股票不再重複查詢。
- v0.16（2026-11-01）：M6 實作中。新增 D37 除權息以官方前後價格為優先、D38 排除掛牌前的興櫃期間；14.2 補上資料集的實測結果（現金增資除權、分割與反分割、證交所 ISIN 清單）與交叉驗證結果；14.1 定義表加上「掛牌前」；`settings.yaml` 新增 `isin` 區塊（9.3）；第 12 節專案結構與 CLI 補上 M6 的檔案與指令。
- v0.15（2026-10-31）：規劃 M6 訊號回測（14.1）與除權息、減資、面額變更的資料與還原方法（14.2）；新增 D32 訊號回測的定義、D33 還原價沿用 Taiwan-Quant-Research 的計算方式、D34 未還原價的假訊號先標記並以還原價對照、D35 回測可指定規則檔與規則、D36 以 Plotly 產生圖表報表；第 2 節把訊號回測納入範圍；8.3 補上跳空的實例。
- v0.14（2026-10-31）：新增 D31：移除題材標籤（第 2 節、9.1、10.1、第 11 節）。
- v0.13（2026-10-31）：第 14 節里程碑加上狀態欄，列出 M4、M5 已驗證與待實測的項目；M3 的內容補上空方 E4–E6；修正排程說明打斷里程碑表格的排版。
- v0.12（2026-10-31）：M5 完成（待交易日實測）。Discord webhook 推播（`notify/discord.py`），超過 2000 字依族群拆成多則（第 11 節）；失敗時推送錯誤通知（7.2）；新增 D30：`update` 失敗也通知（7.1）；`settings.yaml` 新增 `discord` 區塊（9.3）；共用請求流程移到 `screener/http.py`，支援 POST 與 HTTP 429 指定的等待秒數；新增排程腳本 `scripts/register_tasks.ps1`（第 12、14 節）。
- v0.11（2026-10-31）：M4 完成（待交易日盤中實測）。MIS 分批抓取（`data/mis.py`）、暫定 K 棒、交易日與昨收一致性檢查，`scan --dry-run` 可用；FinMind 與 MIS 共用請求流程（`data/http.py`）。記錄 MIS 實測結果（8.2）；明訂盤中 job 的步驟與失敗條件（7.2）；`settings.yaml` 的 `mis` 新增逾時、重試退避與成交價重新查詢設定（9.3）；新增 `Quote`（10.1）；替代價標註與標題時間（第 11 節）；新增 D28：沒有買價時改用最佳賣價（8.2）；D29：爆量倍數由 1.5 改為 1.3（第 3 節、9.2）；E2 的量比改為顯示到小數兩位（10.1）。
- v0.10（2026-10-31）：M3 完成。規則介面、註冊表與參數驗證；前置條件與 E1–E3；`scan --replay` 可用歷史資料跑出結果（推播於 M5，目前需加 `--dry-run`）。新增 D23：歷史不足時條件不成立（第 3 節、5.1）；D24：趨勢只由轉折點與破位修正決定，刪除 Q2（4.2、15.2）；D25：E3 不要求紅 K（5.3）；D26：新增空方規則 E4、E5 與空方前置條件，訊息分多方、空方兩段（第 2、3 節、5.1–5.3、9.2、10.1、第 11 節）；D27：新增空方規則 E6 盤整長黑破前低，不看成交量（第 3 節、5.3、9.2）；門檻比較消除浮點誤差（10.3）；回放的未評估警告文字（第 11 節）；專案結構新增 `rules/conditions.py`、`notify/message.py`、`analysis/numeric.py`、`formatting.py`（第 12 節）。
- v0.9（2026-10-31）：M2 完成。轉折點改為納入今日 K 棒，盤中以暫定 K 棒判斷（D22；4.1、4.2、第 6 節、5.3 E1 備註）；均線四捨五入到小數 6 位以消除浮點誤差（10.3）；新增 `analyze` 工具指令與 `analysis/context.py`（第 12 節）；新增待確認 Q2：多頭跌破月線是否改判盤整（15.2）。
- v0.8（2026-10-31）：M1 完成。記錄 FinMind 實測結果（8.1）；明訂盤後 job 的補抓、失敗與續跑行為（7.1）；`settings.yaml` 新增 `finmind` 區塊（9.3）；`backfill_days` 為日曆天；專案結構新增 `data/base.py`（第 12 節）；爆量的成交量口徑維持現狀（D21）。
- v0.7（2026-10-31）：明訂 `industry` 的判斷方法（9.1、D20）；觀察清單依此重新分類。
- v0.6（2026-10-30）：M0 完成；專案結構新增 `logging_setup.py`。
- v0.5（2026-10-30）：補齊實作前發現的定義缺口（D13–D19）：轉折點起始條件、盤中無成交股票的處理、昨收的來源、一致性檢查的警告文字、回放模式的推播行為、趨勢不限的規則包含資料不足，以及驗證、訊息拆分、排程等次要細節。
- v0.4（2026-10-30）：分類改為「產業鏈位置＋題材」兩個維度；更新觀察清單格式與 Discord 輸出格式。
- v0.3（2026-10-30）：確認空頭突破前頭改判為盤整；規則定義已無待確認項目。
- v0.2（2026-10-30）：頭／底改以收盤價計算；新增趨勢破位修正；刪除 E4；確認長紅 3%、爆量 1.5 倍、三線多排形成當天觸發、族群只用於顯示、未還原價格、不過濾雜訊；新增 `CLAUDE.md`。
- v0.1（2026-10-30）：初版。
