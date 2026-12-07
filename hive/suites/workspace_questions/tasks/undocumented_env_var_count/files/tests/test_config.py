import os


def test_case_0(monkeypatch):
    monkeypatch.setenv("NOTIFY_TEST_SMTP_PORT", "1")
    assert os.environ.get("NOTIFY_TEST_SMTP_PORT") == "1"


def test_case_1(monkeypatch):
    monkeypatch.setenv("NOTIFY_TEST_FAKE_CLOCK", "1")
    assert os.environ.get("NOTIFY_TEST_FAKE_CLOCK") == "1"


def test_case_2(monkeypatch):
    monkeypatch.setenv("NOTIFY_INTEGRATION", "1")
    assert os.environ.get("NOTIFY_INTEGRATION") == "1"


def test_case_3(monkeypatch):
    monkeypatch.setenv("NOTIFY_WEBHOOK_SECRET", "1")
    assert os.environ.get("NOTIFY_WEBHOOK_SECRET") == "1"


def test_case_4(monkeypatch):
    monkeypatch.setenv("NOTIFY_RETRY_BACKOFF_MS", "1")
    assert os.environ.get("NOTIFY_RETRY_BACKOFF_MS") == "1"


def test_case_5(monkeypatch):
    monkeypatch.setenv("NOTIFY_QUEUE_PREFETCH", "1")
    assert os.environ.get("NOTIFY_QUEUE_PREFETCH") == "1"
