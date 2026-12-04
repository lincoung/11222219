# 台北市與高雄市監視器地圖

共用程式：`bin/twlinecam_city_map.py`。

已拆成兩個專用入口：

- 台北：`bin/twlinecam_taipei_map.py`
- 高雄：`bin/twlinecam_kaohsiung_map.py`

兩支程式會自動固定對應城市，輸出放在 `var/twlinecam/<city>/`，不會覆蓋新竹或其他城市的檔案。

## 執行

在專案根目錄執行：

```powershell
python bin/twlinecam_taipei_map.py --action all --workers 3 --per-host 1
python bin/twlinecam_kaohsiung_map.py --action all --workers 3 --per-host 1 --geocode
```

`--geocode` 會用 OpenStreetMap Nominatim 將高雄開放資料的位置文字轉成座標，每筆至少間隔 1.1 秒並快取到 `var/twlinecam/geocode_cache.json`。若不使用此選項，高雄原始資料沒有經緯度的設備仍會寫入清單，但地圖不會有位置點。

政府開放資料來源：

- 台北：[臺北市CCTV設施](https://data.taipei/dataset/detail?id=50a5c4ec-9515-4c30-b83f-30b66e37053d)，含設備編號與 WGS84 座標，未提供串流網址。
- 高雄：[高雄市路口監視器](https://data.gov.tw/dataset/170694)，提供位置名稱，沒有經緯度或公開串流網址。

狀態檢測只測試資料來源提供的串流網址能否建立 HTTP 連線，不下載或分析影像內容。HTTP 成功列為 `available`，錯誤或逾時列為 `unavailable`，未提供網址列為 `untested`；未檢測不算故障。若兩市官方資料均未提供串流網址，報告會完整列出未檢測數，不能據此宣稱攝影機本體正常或故障。

## 輸出

- `<city>_cams.csv`、`<city>_cams.json`：官方設備清單，包含座標、位置、網址欄位及擷取時間。
- `probe_<時間>/report.csv`、`report.json`：每台設備的連線狀態；同一主機併發由 `--per-host` 控制。
- `<city>_map.png`：靜態地圖，左側為行政區界線與設備點位，右側以多欄列出設備狀態，並附圖例、統計與檢測時間。無座標的設備仍列在清單中。

可單獨執行 `--action list`、`probe`、`map`。例如先產生清單，再獨立檢測：

```powershell
python bin/twlinecam_taipei_map.py --action list
python bin/twlinecam_taipei_map.py --action probe --workers 3 --per-host 1
```
