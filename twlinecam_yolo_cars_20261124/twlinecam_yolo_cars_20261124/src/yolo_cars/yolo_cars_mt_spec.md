# yolo_cars_mt：自訂車輛偵測模型（Model Training）規格

狀態：**草案，待確認「待決定事項」後再實作。**

## 目標

`yolo_cars-u.py` 目前用 COCO 預訓練的 `yolov8n.pt` 偵測車輛，在監視器畫面（小目標、低解析度、夜間、雨天）常漏偵測或誤判，影響過線計數的準確度。

本專案用**自己場景的畫面 fine-tune 一個偵測模型**，目標是讓尖峰時段的車流計數誤差降到可用於後續災害情境輸入參數的程度。

不從零訓練，一律從預訓練權重（如 `yolo11s.pt`）fine-tune。

## 先做的便宜實驗（訓練之前）

訓練前先用既有影片確認「不訓練能改善到哪裡」，作為基準線：

1. 換大模型：`yolov8n` → `yolo11m` 或 `yolov8m`。
2. 加大推論解析度（`imgsz=1280`）。
3. 調整 `--confidence`（0.25–0.5）。

用第 5 節的評估方法量測。若已達標，就不必訓練。

## 流程

```
錄影 → 抽幀 → 預標註 → 人工修正 → 切分 → 訓練 → 評估 → 換掉 --model → 補難例再訓練
```

## 一鍵程式與目錄（依 CLAUDE.md 慣例）

| 一鍵程式 | 動作 | 輸入 | 輸出 |
|---|---|---|---|
| `bin/yolo_cars_extract_frames.py` | 從影片抽幀 | `var/recordings/*.mov` 等 | `var/yolo_cars/frames/<來源>/` |
| `bin/yolo_cars_autolabel.py` | 用大模型預標註，產生 YOLO txt | 抽好的幀 | 每張 jpg 旁的 `.txt` |
| `bin/yolo_cars_split.py` | 依來源／時段切分 train/val，產生 `data.yaml` | 已修正的 jpg＋txt | `var/yolo_cars/dataset/` |
| `bin/yolo_cars_train.py` | 呼叫 Ultralytics 訓練 | `var/yolo_cars/dataset/data.yaml` | `var/yolo_cars/runs/<版本>/` |
| `bin/yolo_cars_eval.py` | 在驗證影片上比較模型與人工點算 | 影片、人工點算 CSV、模型 | `var/yolo_cars/eval/<版本>/` |

- `bin/` 只放薄 wrapper，實作放 `src/yolo_cars_mt/`（程式用 `Path.cwd()` 找 `etc/`、`var/`，輸出目錄自動建立）。
- 設定：`etc/yolo_cars.yaml`（類別、預標註模型、訓練參數預設值），進 Git。
- 測試：`tests/yolo_cars_mt/`，不放需要 GPU 或大型模型的測試（用小假資料測切分、格式轉換、類別對應）。
- `var/yolo_cars/` 不進 Git。**模型權重與標註資料都放這裡**；要保存的最終模型與評估報告再移到 `home/ctyang/`（權重超過約 10 MB 不進 Git）。
- 套件：`ultralytics` 目前**不在 `requirements.txt`**，實作時要加入並註明 yolo_cars 使用。

## 1. 抽幀

- 每 N 秒一張（預設 3 秒），輸出 JPEG。
- 檔名含來源與時間：`<來源>_<影片內秒數>.jpg`，方便之後依來源切分與回溯。
- 目標總量：先 1,000 張，視評估結果再擴充到約 3,000 張。
- **涵蓋條件**（比張數重要）：尖峰與離峰、白天與夜間、晴天與雨天、不同攝影機與角度。以 twlinecam 檢測為 `ok` 的路口為主。
- 公開攝影機畫面如果要對外分享模型或資料，需先確認授權。

## 2. 類別

預設四類，編號固定如下（寫在 `etc/yolo_cars.yaml` 與 `data.yaml`）：

| 編號 | 名稱 | 說明 |
|---:|---|---|
| 0 | car | 轎車、休旅車、小客車、小貨車 |
| 1 | motorcycle | 機車（含腳踏車與行人不算，不標） |
| 2 | bus | 公車、遊覽車 |
| 3 | truck | 大貨車、聯結車、工程車 |

標註規則（要在開始標之前定案並寫進文件）：
- 被遮擋超過一半、或小到肉眼無法判斷類別的車，**不標**。
- 同一輛車只標一個框。
- 機車騎士與機車標成同一個框，只標機車。

## 3. 預標註與人工修正

- 預標註：用 `yolo11x.pt`（COCO 的 car/motorcycle/bus/truck 對應到上表 0–3）自動產生 YOLO 格式 txt，`conf=0.25`、`imgsz=1280`。
- 人工修正工具：CVAT 或 Label Studio（本機架設，資料不外流）；不使用雲端標註服務，除非另行決定。
- YOLO 格式：每行 `<類別> <中心x> <中心y> <寬> <高>`，座標為 0–1 的比例。
- 修正後再匯出成 YOLO 格式放回幀目錄。

## 4. 切分與訓練

**切分**：依「來源（攝影機）或日期時段」切，**不隨機切幀**，避免相鄰幀洩漏造成驗證分數虛高。預設留約 20% 的來源當 val；`split` 會印出各集的來源與張數。

**訓練**（預設值，可在 `etc/yolo_cars.yaml` 改）：

```bash
yolo detect train data=var/yolo_cars/dataset/data.yaml \
  model=yolo11s.pt epochs=100 imgsz=960 batch=16 patience=20 \
  device=mps project=var/yolo_cars/runs name=<版本>
```

- 版本命名 `v1`、`v2`…，每版記錄所用資料量與參數。
- `device` 可由參數切換（`mps`、`cpu`、`0`）。

## 5. 評估

兩層指標：

1. **偵測指標**（Ultralytics val 輸出）：各類別 mAP50、precision、recall、混淆矩陣。
2. **過線計數誤差（真正的目標指標）**：
   - 準備 2–3 段**沒有參與訓練**的驗證影片（涵蓋尖峰與夜間），各約 5–10 分鐘。
   - 人工在同一條計數線點算各類車輛數（記成 CSV：`影片, 計數線, 類別, 人工數`）。
   - 用 `yolo_cars-u.py` 以基準模型與各版自訂模型各跑一次，比較每類與總數的**絕對誤差與百分比誤差**。
- 過關門檻先暫定：總數誤差 ≤ 10%、各主要類別誤差 ≤ 15%（見待決定事項）。

## 6. 之後怎麼用

```bash
.venv/bin/python src/yolo_cars/yolo_cars-u.py --video <影片> \
  --model var/yolo_cars/runs/v1/weights/best.pt
```

需要修改 `yolo_cars-u.py`：目前 `COCO_CLASS_NAME_TO_ID`（約第 16–21 行）把類別寫死為 COCO 編號（car=2、motorcycle=3、bus=5、truck=7）。改成載入模型後以 `model.names` 反查「名稱 → 編號」，內建模型與自訂模型都能用；`--vehicle-classes` 維持用名稱指定。這項修改要附測試。

## 7. 持續改進

- 評估時把「模型錯得最多」的畫面（漏偵測、誤判）收集成難例清單，補標註後併入訓練集，訓練下一版。
- 每版保留 `results.csv`、混淆矩陣與第 5 節的計數誤差表，放在 `var/yolo_cars/eval/<版本>/`，比較用。

## 待決定事項

| # | 問題 | 暫定做法 |
|---|---|---|
| 1 | 類別要不要把機車獨立？是否需要更細（例如小貨車、計程車）？ | 四類，機車獨立 |
| 2 | 訓練在哪裡跑？Mac（mps）可跑小模型但較慢；是否有 NVIDIA 機器可用？ | 先用 mps，指令可切換 |
| 3 | 標註工具用 CVAT 還是 Label Studio？誰來修正標註、大約多少人時？ | CVAT 本機 |
| 4 | 第一批抽幀要用哪些攝影機與時段？（需先決定研究範圍與要量測的路口） | 先以 HSZ169 現有影片，再依 twlinecam 地圖挑園區周邊 `ok` 的路口 |
| 5 | 計數誤差的過關門檻？ | 總數 ≤ 10%、各類 ≤ 15% |
| 6 | 公開攝影機畫面是否可用於訓練與分享模型？ | 僅內部使用，待確認授權 |
| 7 | 要不要順便評估追蹤（ID 切換）造成的重複計數？ | 先不做，只看計數誤差 |
| 8 | 抽幀、預標註的程式要放 `src/yolo_cars/` 還是新建 `src/yolo_cars_mt/`？ | 新建 `src/yolo_cars_mt/`，`yolo_cars-u.py` 維持原位 |

## 實作順序

1. 先做「先做的便宜實驗」，建立基準線與人工點算的驗證集。
2. `extract_frames` → `autolabel` → 人工修正（流程跑通後再決定標註量）。
3. `split` → `train`（用小資料、少 epoch 先確認流程）。
4. 修改 `yolo_cars-u.py` 的類別對應。
5. `eval`，比較基準與 v1。
6. 依結果決定是否擴充資料、訓練 v2。
