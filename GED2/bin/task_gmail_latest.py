"""以桌面視窗列出 Gmail 郵件、搜尋郵件並下載所選附件。"""

import argparse
import os
import re
import sys
import tkinter as tk
from concurrent.futures import Future, ThreadPoolExecutor
from itertools import islice
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Callable, TypeVar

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
from src.google_api.gmail import Attachment, Gmail, Message  # noqa: E402
from googleapiclient.errors import HttpError  # noqa: E402

Result = TypeVar("Result")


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


def _search_messages(gmail: Gmail, query: str) -> tuple[list[Message], bool]:
    message_ids = list(islice(gmail.search(query), MAX_SEARCH_RESULTS + 1))
    truncated = len(message_ids) > MAX_SEARCH_RESULTS
    messages = [gmail.get(message_id) for message_id in message_ids[:MAX_SEARCH_RESULTS]]
    messages.sort(key=lambda message: message.received, reverse=True)
    return messages, truncated


def _search_and_download(gmail) -> int:
    query = input("請輸入 Gmail 關鍵字或搜尋條件：").strip()
    if not query:
        print("搜尋條件不可空白。")
        return 2

    messages, truncated = _search_messages(gmail, query)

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


class GmailApp:
    def __init__(self, root: tk.Tk, account: str):
        self.root = root
        self.account = account
        self.gmail: Gmail | None = None
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.messages: list[Message] = []
        self.attachments: dict[str, tuple[Message, Attachment]] = {}
        self.email_var = tk.StringVar(value="尚未連線")
        self.status_var = tk.StringVar(value="請選擇列出最新郵件或搜尋。")

        root.title("Gmail 郵件與附件")
        root.geometry("1000x680")
        root.minsize(760, 500)
        root.protocol("WM_DELETE_WINDOW", self._close)

        toolbar = ttk.Frame(root, padding=10)
        toolbar.pack(fill="x")
        ttk.Label(toolbar, text=f"帳號設定：{account}").pack(side="left")
        ttk.Label(toolbar, textvariable=self.email_var).pack(side="left", padx=(12, 20))
        self.latest_button = ttk.Button(toolbar, text="列出最新 10 封", command=self._load_latest)
        self.latest_button.pack(side="left")
        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(toolbar, textvariable=self.search_var, width=34)
        self.search_entry.pack(side="left", padx=(12, 4), fill="x", expand=True)
        self.search_entry.bind("<Return>", self._search_from_event)
        self.search_button = ttk.Button(toolbar, text="搜尋", command=self._search)
        self.search_button.pack(side="left")

        message_frame = ttk.LabelFrame(root, text="郵件", padding=8)
        message_frame.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        self.message_tree = ttk.Treeview(
            message_frame,
            columns=("received", "sender", "subject"),
            show="headings",
            selectmode="browse",
        )
        for column, heading, width in (
            ("received", "收信時間", 170),
            ("sender", "寄件者", 240),
            ("subject", "主旨", 480),
        ):
            self.message_tree.heading(column, text=heading)
            self.message_tree.column(column, width=width, anchor="w")
        message_scroll = ttk.Scrollbar(message_frame, orient="vertical", command=self.message_tree.yview)
        self.message_tree.configure(yscrollcommand=message_scroll.set)
        self.message_tree.pack(side="left", fill="both", expand=True)
        message_scroll.pack(side="right", fill="y")

        attachment_frame = ttk.LabelFrame(root, text="附件（可多選）", padding=8)
        attachment_frame.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        self.attachment_tree = ttk.Treeview(
            attachment_frame,
            columns=("filename", "subject", "sender"),
            show="headings",
            selectmode="extended",
            height=7,
        )
        for column, heading, width in (
            ("filename", "檔名", 280),
            ("subject", "郵件主旨", 400),
            ("sender", "寄件者", 200),
        ):
            self.attachment_tree.heading(column, text=heading)
            self.attachment_tree.column(column, width=width, anchor="w")
        attachment_scroll = ttk.Scrollbar(attachment_frame, orient="vertical", command=self.attachment_tree.yview)
        self.attachment_tree.configure(yscrollcommand=attachment_scroll.set)
        self.attachment_tree.pack(side="left", fill="both", expand=True)
        attachment_scroll.pack(side="right", fill="y")

        footer = ttk.Frame(root, padding=(10, 0, 10, 10))
        footer.pack(fill="x")
        self.download_button = ttk.Button(
            footer, text="下載選取附件", command=self._download_selected
        )
        self.download_button.pack(side="right")
        ttk.Label(footer, textvariable=self.status_var).pack(side="left", fill="x", expand=True)

    def _set_busy(self, busy: bool) -> None:
        state = "disabled" if busy else "normal"
        for button in (self.latest_button, self.search_button, self.download_button):
            button.configure(state=state)

    def _search_from_event(self, event: tk.Event) -> str:
        if event.widget is self.search_entry:
            self._search()
        return "break"

    def _start_job(
        self,
        task: Callable[[Gmail], Result],
        on_success: Callable[[Result], None],
        status: str,
    ) -> None:
        self._set_busy(True)
        self.status_var.set(status)

        def work() -> tuple[Gmail, str, Result]:
            gmail = self.gmail or open_gmail(self.account)
            email = gmail.email()
            return gmail, email, task(gmail)

        future = self.executor.submit(work)
        self.root.after(100, lambda: self._finish_job(future, on_success))

    def _finish_job(
        self,
        future: Future[tuple[Gmail, str, Result]],
        on_success: Callable[[Result], None],
    ) -> None:
        if not future.done():
            self.root.after(100, lambda: self._finish_job(future, on_success))
            return
        try:
            gmail, email, result = future.result()
            self.gmail = gmail
            self.email_var.set(f"實際登入：{email}")
            on_success(result)
        except Exception as exc:
            self.status_var.set("作業失敗。")
            messagebox.showerror("Gmail 作業失敗", str(exc), parent=self.root)
        finally:
            self._set_busy(False)

    def _load_latest(self) -> None:
        self._start_job(
            lambda gmail: (gmail.latest(), False),
            self._show_messages,
            "正在讀取最新郵件…",
        )

    def _search(self) -> None:
        query = self.search_var.get().strip()
        if not query:
            messagebox.showwarning("搜尋條件", "請輸入 Gmail 搜尋條件。", parent=self.root)
            return
        self._start_job(
            lambda gmail: _search_messages(gmail, query),
            self._show_messages,
            "正在搜尋郵件…",
        )

    def _show_messages(self, result: tuple[list[Message], bool]) -> None:
        messages, truncated = result
        self.messages = messages
        self.attachments.clear()
        self.message_tree.delete(*self.message_tree.get_children())
        self.attachment_tree.delete(*self.attachment_tree.get_children())

        for number, message in enumerate(messages):
            self.message_tree.insert(
                "",
                "end",
                iid=f"message-{number}",
                values=(
                    message.received.isoformat(sep=" ", timespec="seconds"),
                    message.sender or "（未知）",
                    message.subject or "（無主旨）",
                ),
            )
            for attachment in message.attachments:
                iid = f"attachment-{len(self.attachments)}"
                self.attachments[iid] = (message, attachment)
                self.attachment_tree.insert(
                    "",
                    "end",
                    iid=iid,
                    values=(
                        attachment.filename or "（未命名）",
                        message.subject or "（無主旨）",
                        message.sender or "（未知）",
                    ),
                )

        if not messages:
            self.status_var.set("沒有找到符合條件的信件。")
        else:
            status = f"找到 {len(messages)} 封郵件；附件可在下方多選下載。"
            if truncated:
                status += f" 搜尋結果超過 {MAX_SEARCH_RESULTS} 封，只顯示最新結果。"
            self.status_var.set(status)

    def _download_selected(self) -> None:
        selected = [
            self.attachments[iid]
            for iid in self.attachment_tree.selection()
            if iid in self.attachments
        ]
        if not selected:
            messagebox.showwarning("下載附件", "請先在附件清單選取要下載的項目。", parent=self.root)
            return

        def download(gmail: Gmail) -> list[Path]:
            output_dir = PROJECT_ROOT / OUTPUT_DIR
            saved_paths = []
            for number, (message, attachment) in enumerate(selected, start=1):
                filename = _safe_filename(attachment.filename, number)
                data = gmail.attachment_bytes(message.id, attachment)
                saved_paths.append(_write_attachment(output_dir, filename, data))
            return saved_paths

        self._start_job(
            download,
            self._downloads_finished,
            "正在下載附件…",
        )

    def _downloads_finished(self, saved_paths: list[Path]) -> None:
        output_dir = PROJECT_ROOT / OUTPUT_DIR
        self.status_var.set(f"已下載 {len(saved_paths)} 個附件至 {output_dir}")
        messagebox.showinfo(
            "下載完成",
            f"已下載 {len(saved_paths)} 個附件。\n儲存位置：{output_dir}",
            parent=self.root,
        )

    def _close(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


def _main_cli(account: str) -> int:
    try:
        gmail = open_gmail(account)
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
        print("目前執行視窗不接受輸入；請使用 --cli 在終端機執行。", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"檔案操作失敗：{exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n已中斷。", file=sys.stderr)
        return 130


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "account",
        nargs="?",
        default=DEFAULT_ACCOUNT,
        help=f"etc/google_api.yaml 中的帳號名稱（預設：{DEFAULT_ACCOUNT}）",
    )
    parser.add_argument(
        "--cli",
        action="store_true",
        help="使用舊的互動式命令列介面",
    )
    args = parser.parse_args(argv)
    os.chdir(PROJECT_ROOT)

    if args.cli:
        return _main_cli(args.account)
    root = tk.Tk()
    GmailApp(root, args.account)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
