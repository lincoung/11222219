#!/usr/bin/env python3
"""一鍵程式：把新竹縣市攝影機清單與檢測狀態畫成地圖 PNG（左：地圖，右：編號與路口清單）

實作在 src/twlinecam/map_cams.py；請在 CTNotebook 根目錄執行（讀 var/twlinecam/，輸出 var/twlinecam/cams_map_<時間>.png）。
"""

import runpy
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "src/twlinecam/map_cams.py"
sys.argv[0] = str(SCRIPT)
sys.path.insert(0, str(SCRIPT.parent))
runpy.run_path(str(SCRIPT), run_name="__main__")
