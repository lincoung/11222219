"""列出最新 10 封信，或搜尋信件並下載所選附件。"""

import argparse
import re
import os
import sys
from itertools import islice
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ACCOUNT = "personal"
MAX_SEARCH_RESULTS = 100
OUTPUT_DIR = Path("var/task_gmail_search")
VENV_DIR = PROJECT_ROOT / ".venv"
VENV_PYTHON = VENV_DIR / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
if __name__ == "__main__" and VENV_PYTHON.exists() and Path(sys.prefix).resolve() != VENV_DIR.resolve():
    os.execv(str(VENV_PYTHON), [str(VENV_PYTHON), *sys.argv])

sys.path.insert(0, str(PROJECT_ROOT))

from src.google_api import ERRORS, open_gmail  # noqa: E402
from src.google_api.gmail import Attachment, Message  # noqa: E402
from googleapiclient.errors import HttpError  # noqa: E402


def _print_message(number: int, message: Message) -> None:
    print(f"{number}. 收信時間：{message.received.isoformat(sep=' ', timespec='seconds')}")
    print(f"   寄件者：{message.sender or '（未知）'}")
    print(f"   主旨：{message.subject or '（無主旨）'}")


def _safe_filename(filename: str, number: int) -> str:
    name = Path(filename.replace("\\", "/")).name
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    if not name:
        name = f"attachment_{number}"
    if name.split(".", 1)[0].upper() in {"CON", "PRN", "AUX", "NUL"} | {
        f"COM{i}" for i in range(1, 10)
    } | {f"LPT{i}" for i in range(1, 10)}:
        name = f"_{name}"
    return name


def _write_attachment(directory: Path, filename: str, data: bytes) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / filename
    stem, suffix = target.stem, target.suffix
    index = 1
    while True:
        try:
            with target.open("xb") as output:
                output.write(data)
            return target
        except FileExistsError:
            target = directory / f"{stem}_{index}{suffix}"
            index += 1


def _search_and_download(gmail) -> int:
    query = input("請輸入 Gmail 關鍵字或搜尋條件：").strip()
    if not query:
        print("搜尋條件不可空白。")
        return 2

    message_ids = list(islice(gmail.search(query), MAX_SEARCH_RESULTS + 1))
    truncated = len(message_ids) > MAX_SEARCH_RESULTS
    messages = [gmail.get(message_id) for message_id in message_ids[:MAX_SEARCH_RESULTS]]
    messages.sort(key=lambda message: message.received, reverse=True)

    if truncated:
        print(f"搜尋結果超過 {MAX_SEARCH_RESULTS} 封，只顯示最新的 {MAX_SEARCH_RESULTS} 封。")
    if not messages:
        print("沒有找到符合條件的信件。")
        return 0

    attachments: list[tuple[Message, Attachment]] = []
    for message_number, message in enumerate(messages, start=1):
        _print_message(message_number, message)
        for attachment in message.attachments:
            attachments.append((message, attachment))
            print(f"   附件 {len(attachments)}：{attachment.filename or '（未命名）'}")
        print()

    if not attachments:
        print("搜尋結果中沒有附件。")
        return 0

    selection = input("輸入要下載的附件編號（例如 1,3；輸入 all 下載全部；直接 Enter 不下載）：").strip()
    if not selection:
        print("未下載附件。")
        return 0
    if selection.lower() == "all":
        selected = list(range(1, len(attachments) + 1))
    else:
        try:
            selected = list(dict.fromkeys(int(item.strip()) for item in selection.split(",")))
        except ValueError:
            print("附件編號格式錯誤，請用逗號分隔數字。")
            return 2
        if not selected or any(number < 1 or number > len(attachments) for number in selected):
            print(f"附件編號須介於 1 到 {len(attachments)}。")
            return 2

    output_dir = PROJECT_ROOT / OUTPUT_DIR
    for number in selected:
        message, attachment = attachments[number - 1]
        filename = _safe_filename(attachment.filename, number)
        data = gmail.attachment_bytes(message.id, attachment)
        saved_path = _write_attachment(output_dir, filename, data)
        print(f"已下載：{saved_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "account",
        nargs="?",
        default=DEFAULT_ACCOUNT,
        help=f"etc/google_api.yaml 中的帳號名稱（預設：{DEFAULT_ACCOUNT}）",
    )
    args = parser.parse_args(argv)
    os.chdir(PROJECT_ROOT)

    try:
        gmail = open_gmail(args.account)
        print(f"實際登入帳號：{gmail.email()}")
        choice = input("選擇功能：1. 列出最新 10 封信  2. 搜尋信件並下載附件：").strip()
        if choice == "1":
            messages = gmail.latest()
            if not messages:
                print("信箱中沒有找到信件。")
                return 0
            for number, message in enumerate(messages, start=1):
                _print_message(number, message)
                print()
            return 0
        if choice == "2":
            return _search_and_download(gmail)
        print("請輸入 1 或 2。")
        return 2
    except ERRORS as exc:
        print(f"錯誤：{exc}", file=sys.stderr)
        return 1
    except HttpError as exc:
        print(f"Gmail API 錯誤：{exc}", file=sys.stderr)
        return 1
    except EOFError:
        print(
            "目前執行視窗不接受輸入；請在 VS Code 使用 Python 擴充套件的「Run Python File」於終端機執行，"
            "不要使用 Code Runner 的輸出視窗。",
            file=sys.stderr,
        )
        return 2
    except OSError as exc:
        print(f"檔案操作失敗：{exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n已中斷。", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
