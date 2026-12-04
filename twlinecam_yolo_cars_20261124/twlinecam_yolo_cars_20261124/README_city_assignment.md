# 台北市與高雄市監視器位置與可用性

## 官方資料來源

- 台北：[臺北市CCTV設施](https://data.taipei/dataset/detail?id=50a5c4ec-9515-4c30-b83f-30b66e37053d)，提供設備編號、位置與 WGS84 座標；資料不含公開串流網址。即時影像加值利用須依資料集說明向交工處申請。
- 高雄：[高雄市路口監視器](https://data.gov.tw/dataset/170694)，提供警編與位置文字，不含座標或公開串流網址。

因此，官方位置清單本身不能證明攝影機影像目前可用。缺少串流網址的設備會在檢測報告標為 `untested`，不會被當成故障。只有取得公開或授權的串流網址後，才能實際檢測影像。

## 產生位置清單

在專案根目錄執行：

```powershell
python bin/twlinecam_list_taipei_official.py
python bin/twlinecam_list_kaohsiung_official.py
```

輸出：

- `var/twlinecam/taipei/taipei_cams.{json,csv}`：含 WGS84 座標，串流狀態為 `untested`。
- `var/twlinecam/kaohsiung/kaohsiung_cams.{json,csv}`：含官方位置文字；原始資料沒有座標，座標欄位為空。

若要嘗試將高雄位置文字轉成座標，可加 `--geocode`：

```powershell
python bin/twlinecam_list_kaohsiung_official.py --geocode
```

此選項使用 OpenStreetMap Nominatim，對未快取的位置每筆至少間隔 1.1 秒，結果快取於 `var/twlinecam/geocode_cache.json`。未找到座標的項目仍保留在清單中。

## 檢測公開串流

```powershell
python bin/twlinecam_probe.py --input var/twlinecam/taipei/taipei_cams.json
python bin/twlinecam_probe.py --input var/twlinecam/kaohsiung/kaohsiung_cams.json
```

報告會放在該清單所在城市目錄的 `probe_<時間>/`。目前兩市官方清單沒有串流網址，執行後會標示 `untested`；如要判定影像是否可用，需先取得官方或其他授權資料來源提供的串流網址。
