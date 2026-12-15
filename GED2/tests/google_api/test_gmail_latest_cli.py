import importlib.util
from datetime import datetime, timezone
from pathlib import Path

from src.google_api.gmail import Attachment, Message


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = PROJECT_ROOT / "bin" / "task_gmail_latest.py"
SPEC = importlib.util.spec_from_file_location("task_gmail_latest", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
task_gmail_latest = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(task_gmail_latest)


def test_main_defaults_to_personal_and_uses_project_root(monkeypatch, capsys):
    seen = {}

    class FakeGmail:
        def email(self):
            return "personal@example.com"

        def latest(self):
            return []

    def fake_open_gmail(account):
        seen["account"] = account
        return FakeGmail()

    monkeypatch.setattr(task_gmail_latest, "open_gmail", fake_open_gmail)
    monkeypatch.setattr(task_gmail_latest.os, "chdir", lambda path: seen.setdefault("cwd", path))
    monkeypatch.setattr("builtins.input", lambda prompt: "1")

    assert task_gmail_latest.main(["--cli"]) == 0
    assert seen == {"account": "personal", "cwd": PROJECT_ROOT}
    assert "信箱中沒有找到信件。" in capsys.readouterr().out


def test_main_opens_desktop_app_by_default(monkeypatch):
    seen = {}

    class FakeRoot:
        def mainloop(self):
            seen["mainloop"] = True

    root = FakeRoot()
    monkeypatch.setattr(task_gmail_latest.tk, "Tk", lambda: root)
    monkeypatch.setattr(
        task_gmail_latest,
        "GmailApp",
        lambda app_root, account: seen.update(root=app_root, account=account),
    )
    monkeypatch.setattr(task_gmail_latest.os, "chdir", lambda path: None)

    assert task_gmail_latest.main([]) == 0
    assert seen == {"root": root, "account": "personal", "mainloop": True}


def test_search_lists_and_downloads_selected_attachment(monkeypatch, tmp_path, capsys):
    seen = {}
    message = Message(
        "message-1",
        datetime(2026, 12, 14, tzinfo=timezone.utc),
        "sender@example.com",
        "Report",
        attachments=[Attachment(r"..\..\report.pdf", "application/pdf", "attachment-1")],
    )

    class FakeGmail:
        def email(self):
            return "personal@example.com"

        def search(self, query):
            seen["query"] = query
            return iter(["message-1"])

        def get(self, message_id):
            assert message_id == "message-1"
            return message

        def attachment_bytes(self, message_id, attachment):
            assert message_id == "message-1"
            assert attachment.filename == r"..\..\report.pdf"
            return b"pdf-data"

    inputs = iter(["2", "subject:report", "1"])
    monkeypatch.setattr(task_gmail_latest, "open_gmail", lambda account: FakeGmail())
    monkeypatch.setattr(task_gmail_latest.os, "chdir", lambda path: None)
    monkeypatch.setattr(task_gmail_latest, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr("builtins.input", lambda prompt: next(inputs))

    assert task_gmail_latest.main(["--cli"]) == 0
    assert seen["query"] == "subject:report"
    assert (tmp_path / "report.pdf").read_bytes() == b"pdf-data"
    output = capsys.readouterr().out
    assert "report.pdf" in output
    assert "已下載" in output
