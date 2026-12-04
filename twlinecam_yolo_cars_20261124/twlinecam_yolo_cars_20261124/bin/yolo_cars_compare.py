#!/usr/bin/env python3
"""一鍵程式：用多個 YOLO 模型偵測同一段影片，各輸出一支標好車輛框的影片（供人眼比較）

實作在 src/yolo_cars_mt/compare_models.py；請在 CTNotebook 根目錄執行（輸出在 var/yolo_cars/compare/）。
"""

import runpy
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "src/yolo_cars_mt/compare_models.py"
sys.argv[0] = str(SCRIPT)
sys.path.insert(0, str(SCRIPT.parent))
runpy.run_path(str(SCRIPT), run_name="__main__")
