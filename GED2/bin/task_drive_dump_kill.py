#!/usr/bin/env python3
"""一鍵程式：停止背景執行中的 task_drive_dump（會存好進度再結束，下次從中斷處繼續）

實作在 src/task_drive_dump/kill.py；請在 CTNotebook 根目錄執行（設定讀 etc/task_drive_dump.yaml）。
"""

import os
import runpy
import sys
from pathlib import Path

# 不是用專案 .venv 的 Python 執行時，改用 .venv 中的平台對應 Python 重新執行。
VENV_DIR = Path(__file__).resolve().parent.parent / ".venv"
VENV_PYTHON = VENV_DIR / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
if VENV_PYTHON.exists() and Path(sys.prefix).resolve() != VENV_DIR.resolve():
    os.execv(str(VENV_PYTHON), [str(VENV_PYTHON), *sys.argv])

SCRIPT = Path(__file__).resolve().parent.parent / "src/task_drive_dump/kill.py"
sys.argv[0] = str(SCRIPT)
sys.path.insert(0, str(SCRIPT.parent))
runpy.run_path(str(SCRIPT), run_name="__main__")
