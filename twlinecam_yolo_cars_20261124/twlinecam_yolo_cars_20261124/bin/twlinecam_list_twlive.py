#!/usr/bin/env python3
"""一鍵程式：從 tw.live 抓新竹市攝影機清單到 var/twlinecam/

實作在 src/twlinecam/list_cams_twlive.py；請在 CTNotebook 根目錄執行（輸出寫 var/）。
"""

import runpy
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "src/twlinecam/list_cams_twlive.py"
sys.argv[0] = str(SCRIPT)
sys.path.insert(0, str(SCRIPT.parent))
runpy.run_path(str(SCRIPT), run_name="__main__")
