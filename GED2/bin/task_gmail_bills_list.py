#!/usr/bin/env python3
"""只連線 Gmail 列出有哪些帳單信（不下載附件、不改狀態）。

設定檔同 task_gmail_bills_fetch.py（etc/task_gmail_bills.yaml）。
"""

import os
import sys
from pathlib import Path

# 不是用專案 .venv 的 Python 執行時，改用 .venv 中的平台對應 Python 重新執行。
VENV_DIR = Path(__file__).resolve().parent.parent / ".venv"
VENV_PYTHON = VENV_DIR / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
if VENV_PYTHON.exists() and Path(sys.prefix).resolve() != VENV_DIR.resolve():
    os.execv(str(VENV_PYTHON), [str(VENV_PYTHON), *sys.argv])

sys.argv.insert(1, "--list")
sys.path.insert(0, str(Path(__file__).resolve().parent))

from task_gmail_bills_fetch import main

if __name__ == "__main__":
    sys.exit(main())
