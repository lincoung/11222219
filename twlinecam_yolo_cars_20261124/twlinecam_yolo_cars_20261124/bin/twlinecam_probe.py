#!/usr/bin/env python3
"""一鍵程式：逐台檢測新竹市攝影機是否有畫面（每台取流 5 秒）

實作在 src/twlinecam/probe_cams.py；請在 CTNotebook 根目錄執行（讀 var/twlinecam/ 的清單，報告寫 var/twlinecam/probe_<時間>/）。
"""

import runpy
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "src/twlinecam/probe_cams.py"
sys.argv[0] = str(SCRIPT)
sys.path.insert(0, str(SCRIPT.parent))
runpy.run_path(str(SCRIPT), run_name="__main__")
