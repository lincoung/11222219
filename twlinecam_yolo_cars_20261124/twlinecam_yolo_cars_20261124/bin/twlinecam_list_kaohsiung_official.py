#!/usr/bin/env python3
"""從高雄市政府開放資料產生監視器位置清單。"""

import runpy
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "src/twlinecam/list_cams_official.py"
sys.argv = [str(SCRIPT), "--city", "kaohsiung", *sys.argv[1:]]
sys.path.insert(0, str(SCRIPT.parent))
runpy.run_path(str(SCRIPT), run_name="__main__")
