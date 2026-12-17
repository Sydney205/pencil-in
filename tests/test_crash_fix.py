"""The calendar client is never shared between threads, the events cache is
reloaded by one thread at a time, and the calendar can't be browsed endlessly.
No network: Google is replaced with fakes."""

import sys
import threading
import time
import types
from datetime import date

import pytest

# Stub the Google libraries when they aren't installed, so these tests run anywhere.
if "googleapiclient" not in sys.modules:
    try:
        import googleapiclient.discovery  # noqa: F401
    except ImportError:
        g = types.ModuleType("googleapiclient")
        g.discovery = types.ModuleType("googleapiclient.discovery")
        g.discovery.build = lambda *a, **k: object()
        g.errors = types.ModuleType("googleapiclient.errors")
        g.errors.HttpError = type("HttpError", (Exception,), {})
        sys.modules.update({"googleapiclient": g, "googleapiclient.discovery": g.discovery,
                            "googleapiclient.errors": g.errors})
        oauth = types.ModuleType("google.oauth2")
        oauth.service_account = types.ModuleType("google.oauth2.service_account")
        oauth.service_account.Credentials = object
        sys.modules.setdefault("google", types.ModuleType("google"))
        sys.modules.update({"google.oauth2": oauth, "google.oauth2.service_account": oauth.service_account})

import calendar_service  # noqa: E402
import config  # noqa: E402
import web_ui  # noqa: E402


@pytest.fixture()
def fake_google(monkeypatch):
    built = []
    monkeypatch.setattr(config, "CALENDAR_ID", "cal@example")
    monkeypatch.setattr(calendar_service, "_load_credentials", lambda *a, **k: "creds")

    def fake_build(*a, **k):
        client = object()
        built.append(client)
        return client

    monkeypatch.setattr(calendar_service, "build", fake_build)
    monkeypatch.setattr(calendar_service, "_local", threading.local())
    return built


def test_each_thread_gets_its_own_client(fake_google):
    seen = []

    def grab():
        seen.append(calendar_service.get_service())
        seen.append(calendar_service.get_service())  # same thread: reused

    threads = [threading.Thread(target=grab) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(fake_google) == 3
    for i in range(0, 6, 2):
        assert seen[i] is seen[i + 1]
    assert len({id(c) for c in seen}) == 3


def test_only_one_thread_reloads_the_events(monkeypatch):
    calls = []

    def slow_fetch():
        calls.append(1)
        time.sleep(0.2)
        with calendar_service._cache_lock:
            calendar_service._cache = (time.monotonic(), ["event"])
        return ["event"]

    monkeypatch.setattr(calendar_service, "_cache", None)
    monkeypatch.setattr(calendar_service, "_fetch_events", slow_fetch)
    results = []
    threads = [threading.Thread(target=lambda: results.append(calendar_service.list_calendar_events()))
               for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert calls == [1]
    assert results == [["event"]] * 5


def test_far_off_dates_are_brought_back_into_range():
    today = date(2026, 12, 17)
    _, anchor, _ = web_ui.parse_view_args("month", "2050-02-21", None, today)
    assert anchor == date(2028, 12, 31)
    _, anchor, _ = web_ui.parse_view_args("agenda", "1990-01-01", None, today)
    assert anchor == date(2024, 1, 1)
    _, anchor, _ = web_ui.parse_view_args("agenda", "2027-06-09", None, today)
    assert anchor == date(2027, 6, 9)
