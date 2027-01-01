"""Push notifications: subscription checks, the private-calendar store, and an
encrypted push that a browser could decrypt. No network: Google and the push
service are replaced with fakes."""

import base64
import json
import os
import threading
from datetime import datetime

import pytest

pytest.importorskip("pywebpush")
import http_ece  # noqa: E402  (installed with pywebpush)
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat  # noqa: E402

import config  # noqa: E402
import push_service  # noqa: E402


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


class FakeRequest:
    def __init__(self, fn):
        self.fn = fn

    def execute(self):
        return self.fn()


class FakeEvents:
    def __init__(self, store):
        self.store = store

    def list(self, calendarId, **_):
        return FakeRequest(lambda: {"items": list(self.store.values())})

    def insert(self, calendarId, body):
        def run():
            self.store[body["id"]] = body
            return body
        return FakeRequest(run)

    def update(self, calendarId, eventId, body):
        return self.insert(calendarId, body)

    def delete(self, calendarId, eventId):
        return FakeRequest(lambda: self.store.pop(eventId, None))


class FakeService:
    def __init__(self):
        self.rows = {}

    def events(self):
        return FakeEvents(self.rows)


@pytest.fixture()
def push(monkeypatch):
    browser_key = ec.generate_private_key(ec.SECP256R1())
    auth = os.urandom(16)
    vapid = ec.generate_private_key(ec.SECP256R1())
    monkeypatch.setattr(config, "VAPID_PUBLIC_KEY", b64(vapid.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)))
    monkeypatch.setattr(config, "VAPID_PRIVATE_KEY", b64(vapid.private_numbers().private_value.to_bytes(32, "big")))
    monkeypatch.setattr(config, "PUSH_ENABLED", True)
    monkeypatch.setattr(config, "PUBLIC_BASE_URL", "https://pencil-in.example")
    service = FakeService()
    monkeypatch.setattr(push_service, "_thread_service", lambda: service)
    monkeypatch.setattr(push_service, "_store_cal_id", "private-cal")
    monkeypatch.setattr(push_service, "_subs", None)
    sub = {
        "endpoint": "https://push.example/send/abc123",
        "keys": {
            "p256dh": b64(browser_key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)),
            "auth": b64(auth),
        },
    }
    return {"sub": sub, "service": service, "browser_key": browser_key, "auth": auth}


@pytest.mark.parametrize("bad", [
    None, {}, {"endpoint": "http://insecure.example/x", "keys": {"p256dh": "a", "auth": "b"}},
    {"endpoint": "https://push.example/x", "keys": {"p256dh": "a"}},
    {"endpoint": "https://push.example/" + "x" * 2000, "keys": {"p256dh": "a", "auth": "b"}},
])
def test_rejects_malformed_subscriptions(push, bad):
    assert push_service.subscribe(bad) is False
    assert push_service.subscriber_count() == 0


def test_subscriptions_are_stored_and_reloaded(push):
    assert push_service.subscribe(push["sub"]) is True
    assert push_service.subscribe(push["sub"]) is True  # re-sent on every visit: no duplicate
    assert len(push["service"].rows) == 1
    push_service._subs = None  # as after a redeploy
    assert push_service.subscriber_count() == 1
    push_service.unsubscribe(push["sub"]["endpoint"])
    assert push_service.subscriber_count() == 0 and not push["service"].rows


def test_new_event_push_is_encrypted_for_the_browser(push, monkeypatch):
    push_service.subscribe(push["sub"])
    sent = []
    done = threading.Event()

    import requests

    ok = requests.Response()
    ok.status_code, ok.reason, ok._content = 201, "Created", b""

    def fake_post(url, data=None, headers=None, timeout=None, **_):
        sent.append((url, data, headers))
        done.set()
        return ok

    monkeypatch.setattr("pywebpush.requests.post", fake_post)
    push_service.notify_new_event("ss123", "COS 102 - Problem Solving", "Live class",
                                  datetime(2026, 12, 8, 15, 0, tzinfo=config.TZ),
                                  datetime(2026, 12, 8, 16, 0, tzinfo=config.TZ))
    assert done.wait(10)
    url, body, headers = sent[0]
    assert url == push["sub"]["endpoint"]
    assert headers["Authorization"].startswith("vapid ")
    payload = json.loads(http_ece.decrypt(body, private_key=push["browser_key"], auth_secret=push["auth"],
                                          version="aes128gcm"))
    assert payload == {
        "title": "New Live class",
        "body": "COS 102 - Problem Solving\nTue 8 Dec · 3 PM – 4 PM",
        "url": "/?view=agenda&date=2026-12-08#ev-ss123",
        "tag": "ev-ss123",
    }


def test_expired_subscriptions_are_removed(push, monkeypatch):
    push_service.subscribe(push["sub"])

    import requests

    gone = requests.Response()
    gone.status_code, gone.reason, gone._content = 410, "Gone", b"gone"
    monkeypatch.setattr("pywebpush.requests.post", lambda *a, **k: gone)
    push_service._send_all({"title": "t", "body": "b"})
    assert push_service.subscriber_count() == 0
