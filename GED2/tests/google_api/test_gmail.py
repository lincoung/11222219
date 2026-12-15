from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from src.google_api.gmail import Gmail, Message


def test_latest_returns_available_messages_sorted_by_received_time(monkeypatch):
    gmail = Gmail.__new__(Gmail)
    messages_api = Mock()
    messages_api.list.return_value.execute.return_value = {
        "messages": [{"id": "older"}, {"id": "newer"}, {"id": "middle"}]
    }
    gmail._svc = Mock()
    gmail._svc.users.return_value.messages.return_value = messages_api

    received = {
        "older": Message("older", datetime(2026, 12, 1, tzinfo=timezone.utc), "a@example.com", "Older"),
        "newer": Message("newer", datetime(2026, 12, 3, tzinfo=timezone.utc), "b@example.com", "Newer"),
        "middle": Message("middle", datetime(2026, 12, 2, tzinfo=timezone.utc), "c@example.com", "Middle"),
    }
    monkeypatch.setattr(Gmail, "get", lambda self, message_id: received[message_id])

    assert [message.id for message in gmail.latest()] == ["newer", "middle", "older"]
    messages_api.list.assert_called_once_with(userId="me", maxResults=10)


def test_latest_rejects_limits_outside_gmail_api_range():
    gmail = Gmail.__new__(Gmail)
    with pytest.raises(ValueError, match="1 到 500"):
        gmail.latest(0)
