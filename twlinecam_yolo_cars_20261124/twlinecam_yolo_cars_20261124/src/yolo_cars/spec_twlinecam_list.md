# twlinecam：新竹市攝影機清單與運作檢測

## 目標

1. 用 Playwright 到 livecam.tw 抓出**新竹市**（不含新竹縣）所有攝影機清單。
2. 對清單中每台攝影機實際取流 2 秒，確認它真的有在運作。

## 已決定事項

| 項目 | 決定 |
|---|---|
| 清單來源 | Playwright 瀏覽 livecam.tw |
| 串流類型 | 只檢測 MJPEG 與 HLS；其他類型標為 `unsupported`，並盡量標示格式 |
| 共用程式 | 把 `tw-live-cam-mac.py` 內的 ffmpeg 相關函式抽成共用模組 |
| 範圍 | 只有新竹市，不含新竹縣 |
| 輸出 | CSV 與 JSON 兩種都產生 |

## 程式拆分

兩個一鍵程式，中間以清單檔交接：

| 一鍵程式 | 動作 | 輸出 |
|---|---|---|
| `bin/twlinecam_list.py` | 抓清單 | `var/twlinecam/hsinchu_cams.json` 與 `.csv` |
| `bin/twlinecam_probe.py` | 逐台檢測 | `var/twlinecam/probe_<YYYYmmdd_HHMMSS>/report.json`、`report.csv`、`shots/` |

目錄（依 CLAUDE.md 慣例）：

```
bin/twlinecam_list.py          # 薄 wrapper
bin/twlinecam_probe.py         # 薄 wrapper
src/twlinecam/
  list_cams.py                 # Playwright 抓清單
  probe_cams.py                # 逐台檢測
  streamtype.py                # 由 URL／Content-Type 判斷串流格式
  ffmpeg_utils.py              # 共用：find_tool、probe_size、解碼指令等
  README.md
tests/twlinecam/
```

`etc/twlinecam.yaml`（選用）：worker 數、單台逾時、判定門檻。無此檔時用預設值。

## 一、抓清單（list）

- 以 Playwright（chromium）開啟 livecam.tw，篩選縣市為新竹市。
- 優先攔截頁面實際發出的 XHR／JSON 回應來取資料，不要硬解 DOM。若攔不到，才退回解析 DOM。
- 處理分頁、捲動載入。
- 只收新竹市。篩選條件是縣市欄位等於「新竹市」。若網站沒有縣市欄位，才用名稱或座標判斷，並在報告裡標註。
- 輸出欄位：

| 欄位 | 說明 |
|---|---|
| `id` | 穩定識別碼，優先用網站 ID，否則用 URL hash |
| `name` | 攝影機名稱 |
| `city` | 固定為「新竹市」 |
| `location` | 路口或地址描述（若有） |
| `lat`, `lon` | 座標（若有） |
| `source_page` | livecam.tw 上的頁面 URL |
| `stream_url` | 實際串流網址 |
| `stream_type` | `mjpeg`／`hls`／`rtsp`／`youtube`／`iframe`／`unknown` |
| `fetched_at` | 抓取時間（含時區） |

- 抓到的數量與頁面顯示總數不一致時，在 stderr 警告。
- `list` 只抓資料，不連串流。

## 二、串流類型判斷（streamtype）

依序判斷：

1. URL scheme／副檔名：`.m3u8` 為 `hls`，`rtsp://` 為 `rtsp`，`youtube.com`／`youtu.be` 為 `youtube`。
2. URL 特徵：`/zms?`、`/mjpg/`、`mjpeg`、`nph-` 等視為 `mjpeg` 候選。
3. 不確定時，對 URL 發一個 HEAD／帶 `Range` 的 GET，看 `Content-Type`：`multipart/x-mixed-replace` 為 `mjpeg`，`application/vnd.apple.mpegurl` 為 `hls`。
4. 仍無法判斷標為 `unknown`。

只有 `mjpeg` 與 `hls` 會被檢測。其他類型一律在報告中標為 `unsupported`，並保留 `stream_type`，讓之後能決定要不要擴充。

## 三、逐台檢測（probe）

### 流程

對每台 `mjpeg`／`hls` 攝影機：

1. 用共用 ffmpeg 解碼 5 秒，輸出固定幀率（預設 5 fps）的 raw frame。
   - MJPEG 加 `-f mpjpeg`。HLS 不指定，讓 ffmpeg 自動偵測。
   - 設 `-rw_timeout`，並用 watchdog 在逾時後強制結束。
2. 統計幀數，並存下第一張與最後一張為 `shots/<id>_first.jpg` 與 `<id>_last.jpg`。
3. 比較首尾兩張，判斷畫面是否凍結。
4. 寫入結果。

只檢測，不編碼成影片。

### 狀態

| status | 條件 |
|---|---|
| `ok` | 幀數達門檻，且首尾畫面有明顯差異 |
| `frozen` | 有幀數，但畫面幾乎相同（串流活著、影像卡住） |
| `no_frames` | 連線成功但沒有解出畫面 |
| `timeout` | 連線或讀取逾時 |
| `error` | 其他錯誤，錯誤訊息寫入 `error` 欄位 |
| `unsupported` | 不是 mjpeg 或 hls |

凍結判斷：首尾兩張縮成小圖後取平均絕對差，低於門檻即為 `frozen`。夜間攝影機畫面本來就變化小，因此門檻要可設定，預設值要保守。

### 報告欄位

`id`、`name`、`stream_type`、`status`、`frames`、`duration_sec`、`width`、`height`、`mean_diff`、`first_shot`、`last_shot`、`error`、`checked_at`。

CSV 與 JSON 內容相同。JSON 另含摘要：總數、各 status 數量、執行時間、使用的參數。

### 平行與禮貌

- 用 thread pool，預設 1 個 worker（依序檢測），可設定。
- 對同一個 host 同時最多 2 條連線，避免壓垮同一台 NVR。
- 單台總時限約 5 秒加 15 秒緩衝。
- 單台失敗不得中斷整體流程。
- 結束碼：只要流程跑完就回傳 0，攝影機壞掉不算程式失敗。清單檔不存在時才回傳非 0。

## probe 實作現況（`src/twlinecam/probe_cams.py`）

- 以 CLI 參數調整，**沒有做 `etc/twlinecam.yaml`**：`--seconds 2`、`--workers 1`、`--per-host 2`、`--min-frames 2`、`--freeze-threshold 0.3`、`--limit`、`--id`。
- 幀數是用 ffmpeg `-fps_mode passthrough` ＋ `showinfo` 數**真實解碼的幀**，不用 `fps` 濾鏡（濾鏡會複製最後一張補滿，掩蓋串流停滯）。第一張與最後一張以同一個 ffmpeg 的多輸出寫出。
- `unknown` 格式會連線看 Content-Type；回應不是 200 時維持 unsupported，並把 `HTTP 404 text/html` 之類寫進 `error`。
- 實測（2026-11-22，181 台）：`ok` 89、`frozen` 63、`no_frames` 25、`unsupported` 4，耗時約 7.7 分鐘。
  - 正常攝影機 5 秒約 24–26 幀；`frozen` 幾乎都是 2–4 幀後串流停住；`no_frames`（1 幀）是 ZoneMinder 的「Not connected」黑底畫面，代表攝影機離線。單台重測結果相同。
  - 公路局 `thb.gov.tw` 7 支中 3 支可正常取流，4 支回 404。

## 共用模組重構

從 [tw-live-cam-mac.py](tw-live-cam-mac.py) 抽到 `src/twlinecam/ffmpeg_utils.py`：

- `find_tool`
- `has_encoder`
- `probe_size`，改成接受 URL 與格式參數。
- 解碼指令的組裝。

`tw-live-cam-mac.py` 改成從共用模組 import，行為不變。需先確認 `bin/camera_hsz169.py` 仍可正常執行。`tw-live-cam-u.py` 先不動。

## 套件

- `playwright`：寫入 `requirements.txt`，註明 twlinecam 使用，並需執行 `playwright install chromium`。
- `numpy`、`Pillow`：已有。
- `ffmpeg`、`ffprobe`：系統需安裝。

## 測試（pytest）

- `streamtype`：各種 URL 與 Content-Type 的判斷。
- 清單解析：用存檔的 JSON／HTML fixture，不連真實網站。
- 檢測判定：用本機產生的短 MJPEG 或檔案餵 ffmpeg，涵蓋 ok、frozen、no_frames、timeout。
- 不放需要外網的測試。

## 已勘查的 livecam.tw 結構（2026-11-22）

- 新竹市頁面：`https://livecam.tw/hsinchu-city/`，分三區：東區（`/hsinchu-city/east-district/`，76 支）、北區（`north-district`）、香山區（`xiangshan-district`）。新竹縣是另一個頁面 `/hsinchu-county/`，不要抓。
- 縣市選單有「新竹市」「新竹市(水利)」「新竹縣」「新竹縣(水利)」。「新竹市(水利)」使用另一組 API，是否納入見下方待確認。
- 攝影機卡片是 server-side 渲染的 HTML，`curl` 即可取得，不需要等 JS：

  ```html
  <div class="card" data-cam-id="HSZ033">
    <a href="/cam/HSZ033/" class="card-link">
      <img data-mjpeg="…/zms?mode=single&monitor=100…"
           data-fallback="…/zms?monitor=100…" alt="光復路與大學路(往市區)">
      <div class="card-title">光復路與大學路(往市區)</div>
  ```

  - `data-cam-id`：攝影機 ID（如 `HSZ033`）。
  - `alt`／`card-title`：名稱。
  - `data-fallback`：完整 MJPEG 串流網址。`data-mjpeg` 是單張快照模式（`mode=single`）。
- 串流主機包括 `nvr1`／`nvr2`／`nvr3.hccg.gov.tw`（新竹市政府 ZoneMinder，MJPEG）以及 `cctv-ss0x.thb.gov.tw:443`（公路局，需實測格式）。

### 座標

- 清單頁沒有座標，單台頁面 `/cam/<ID>/` 的空氣品質元件有 `data-lat`／`data-lng`（每台不同，為該攝影機位置）。
- `list` 會逐台抓單台頁面（Playwright、停用 JS、每台間隔 0.5 秒，181 台約 3 分鐘）。超出台灣範圍的值視為無效。
- 已有座標的攝影機會沿用上次的 `hsinchu_cams.json`，不重抓。`--refresh-coords` 全部重抓，`--no-coords` 不連線抓新座標（仍保留上次已有的）。
- 實測 181 台全部取得座標；座標來自 livecam.tw，精確度（路口或附近）未經驗證。
- probe 報告也帶 `lat`、`lon`。

### 對實作的影響（list 已實作，`src/twlinecam/list_cams.py`）

- 城市頁 `/hsinchu-city/` 一頁就列出全部 181 支（東區 76＋北區 98＋香山區 7），不需要再走子頁；以頁面標題的「N 支」與各區標題的支數核對，不符會在 stderr 警告。
- 頁面的縮圖腳本會把 `data-fallback` 逐一取走，所以 Playwright 以**停用 JavaScript** 的 context 讀取原始 HTML，否則會缺串流網址。
- 以 `data-cam-id` 去重。
- 公路局 `thb.gov.tw` 共 7 支，URL 看不出格式，`stream_type` 為 `unknown`，留給 probe 用 Content-Type 判斷。

## 已定案的處理方式

- **密碼**：串流網址中的 `user=viewer&pass=--` 是公開的閱覽帳號，**不做遮蔽**，報告與清單照實寫入完整網址。
- **`tw-live-cam-u.py`**：不修改。共用重構只動 `tw-live-cam-mac.py`。

## 待確認

- 「新竹市(水利)」是水利署的 API（`fhyv.wra.gov.tw/FhyWeb/v1/Api/CCTV/WRA/Cameras/...`），不屬於市政府 NVR。要不要併入新竹市清單？預設不併入，只抓 `/hsinchu-city/` 的三個行政區。
- 公路局 `cctv-ss0x.thb.gov.tw` 串流格式需實測（可能是 HLS 或 flv）。
- livecam.tw 的 robots／使用條款：清單只抓一次，頁面間隔至少 1 秒。
