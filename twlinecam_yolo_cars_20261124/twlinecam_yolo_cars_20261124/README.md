# twlinecam + yolo_cars 原始碼包

由 CTNotebook 的 `bin/pack_yolo_cam.py` 打包（20261124）。

## 開始

```bash
unzip twlinecam_yolo_cars_20261124.zip -d my_project && cd my_project
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
brew install ffmpeg        # 取流、錄影需要
```

所有程式都**以這個專案根目錄為工作目錄**執行，輸出寫到 `var/`（自動建立）。

## 內容

| 路徑 | 說明 |
|---|---|
| `bin/twlinecam_list.py` | 從 livecam.tw 抓新竹市攝影機清單 → `var/twlinecam/hsinchu_cams.{json,csv}` |
| `bin/twlinecam_list_twlive.py` | 從 tw.live 抓新竹市攝影機清單（純 HTTP，livecam.tw 被擋時用；沿用上次快取，`--refresh` 全部重抓） → `var/twlinecam/hsinchu_cams.{json,csv}` |
| `bin/twlinecam_list_taipei_twlive.py` | 從 tw.live 抓台北市各行政區攝影機清單 → `var/twlinecam/taipei/taipei_cams.{json,csv}` |
| `bin/twlinecam_list_kaohsiung_twlive.py` | 從 tw.live 抓高雄市各行政區攝影機清單 → `var/twlinecam/kaohsiung/kaohsiung_cams.{json,csv}` |
| `bin/twlinecam_list_taipei_official.py` | 從台北市政府開放資料抓位置與 WGS84 座標；未提供串流網址 → `var/twlinecam/taipei/` |
| `bin/twlinecam_list_kaohsiung_official.py` | 從高雄市政府開放資料抓設備位置；未提供串流網址 → `var/twlinecam/kaohsiung/` |
| `bin/twlinecam_probe.py` | 逐台取流檢測是否有畫面（`--limit`、`--id`） → `var/twlinecam/probe_<時間>/` |
| `bin/twlinecam_map.py` | 把攝影機清單與檢測狀態畫成地圖 PNG（左地圖、右清單；含科學園區輪廓與國道） → `var/twlinecam/cams_map_<時間>.png` |
| `bin/yolo_cars_compare.py` | 用多個 YOLO 模型偵測同一段影片，各輸出一支標好車輛框的影片 → `var/yolo_cars/compare/` |
| `src/twlinecam/`、`src/yolo_cars_mt/` | 上面各支的實作 |
| `src/yolo_cars/` | 公路攝影機錄影與 YOLO 車輛偵測（直接執行 `.py`，錄影輸出在 `var/recordings/`）；規格見 `yolo_cars_mt_spec.md` |
| `etc/twlinecam/` | 縣市輪廓、科學園區與國道路線（地圖用，不需連網） |
| `tests/` | 測試：`.venv/bin/python -m pytest -q` |

## 附帶的資料（`var/`）

包內的 `var/` 是原作者已算好的結果，可以直接使用或對照，不必重跑：

| 路徑 | 內容 |
|---|---|
| `var/twlinecam/hsinchu_cams.{json,csv}` | 新竹市攝影機清單（含座標） |
| `var/twlinecam/probe_<時間>/` | 取流檢測報告（`report.json`／`.csv`）與每台截圖 `shots/` |
| `var/twlinecam/cams_map_*.png` | 攝影機地圖 |
| `var/twlinecam/overlays_*.json`、`towns-10t.json` | 科學園區、國道與縣市輪廓的原始下載快取 |
| `var/yolo_cars/compare/` | 模型比較的統計表（`*_summary.csv`）與每幀車輛數 |

本包**含影片與模型權重**：`var/recordings/`（原始錄影）、`var/yolo_cars/compare/`（標框影片）、`var/yolo_cars/models/`（`.pt` 權重，放著就不用再下載）。
