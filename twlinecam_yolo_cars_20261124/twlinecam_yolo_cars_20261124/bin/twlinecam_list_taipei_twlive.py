#!/usr/bin/env python3
"""從 tw.live 抓台北市攝影機清單到 var/twlinecam/taipei/。"""

import runpy
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "src/twlinecam/list_cams_twlive.py"
sys.argv = [str(SCRIPT), "--city", "taipei", *sys.argv[1:]]
sys.path.insert(0, str(SCRIPT.parent))
runpy.run_path(str(SCRIPT), run_name="__main__")
