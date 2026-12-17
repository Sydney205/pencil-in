"""Web push notifications: tell subscribed devices when a new event is added.

How it fits together:
- Browsers subscribe from the calendar page (static/app.js) and send their push
  subscription to /api/push/subscribe. Every visit re-sends it, so the list heals
  itself if it is ever lost.
- Subscriptions are kept in memory and saved in a small private calendar owned by
  the service account ("PencilIn push subscribers", one entry per device). That
  calendar is invisible to students and survives redeploys, without needing a
  database. Set PUSH_STORE_CALENDAR_ID to use a specific calendar instead.
- create_calendar_event() calls notify_new_event() for genuinely new events
  (not refreshed duplicates), from both the Telegram bot and the admin page.

Needs VAPID_PUBLIC_KEY and VAPID_PRIVATE_KEY (see README). Without them push is
simply switched off and the rest of the app works as before.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from datetime import datetime
from urllib.parse import urlsplit

import config

log = logging.getLogger(__name__)

STORE_SUMMARY = "PencilIn push subscribers"
STORE_SCOPES = ["https://www.googleapis.com/auth/calendar"]  # needed to create its own calendar
MAX_SUBSCRIPTIONS = 5000
MAX_ENDPOINT_LENGTH = 1000

_lock = threading.Lock()
_subs: dict[str, dict] | None = None  # endpoint -> {"endpoint", "keys": {"p256dh", "auth"}}
_store_cal_id: str | None = None  # the private subscriber calendar, found or created once
_store_lock = threading.Lock()
# One Calendar client per thread: googleapiclient's httplib2 transport is not
# thread-safe, and sharing one client across threads can crash the process.
_local = threading.local()


def enabled() -> bool:
    return config.PUSH_ENABLED


def public_key() -> str:
    return config.VAPID_PUBLIC_KEY


# ---------------------------------------------------------------------------
# Subscription store (private calendar + in-memory copy)
# ---------------------------------------------------------------------------

def _entry_id(endpoint: str) -> str:
    # Calendar event ids: base32hex characters (0-9, a-v); hex digits qualify.
    return "p" + hashlib.sha1(endpoint.encode("utf-8")).hexdigest()[:31]


def _thread_service():
    """This thread's Calendar client for the subscriber store."""
    service = getattr(_local, "service", None)
    if service is None:
        from googleapiclient.discovery import build

        from calendar_service import _load_credentials

        service = build("calendar", "v3", credentials=_load_credentials(STORE_SCOPES), cache_discovery=False)
        _local.service = service
    return service


def _get_store():
    """(service, calendar_id) for the private subscriber calendar, created on first use.

    The service belongs to the calling thread; don't hand it to another thread.
    """
    global _store_cal_id
    service = _thread_service()
    if _store_cal_id is None:
        with _store_lock:
            if _store_cal_id is None:
                _store_cal_id = _find_or_create_store(service)
    return service, _store_cal_id


def _find_or_create_store(service) -> str:
    cal_id = config.PUSH_STORE_CALENDAR_ID
    if not cal_id:
        page_token = None
        while not cal_id:
            page = service.calendarList().list(pageToken=page_token, minAccessRole="owner").execute()
            for item in page.get("items", []):
                if item.get("summary") == STORE_SUMMARY:
                    cal_id = item["id"]
                    break
            page_token = page.get("nextPageToken")
            if not page_token:
                break
    if not cal_id:
        created = service.calendars().insert(body={
            "summary": STORE_SUMMARY,
            "description": "Internal: web push subscriptions for PencilIn. Not a schedule.",
            "timeZone": config.DEFAULT_TIMEZONE,
        }).execute()
        cal_id = created["id"]
        log.info("Created the private push-subscriber calendar")
    return cal_id


def _load() -> dict[str, dict]:
    global _subs
    if _subs is None:
        subs: dict[str, dict] = {}
        try:
            service, cal_id = _get_store()
            page_token = None
            while True:
                page = service.events().list(calendarId=cal_id, maxResults=2500, pageToken=page_token,
                                             showDeleted=False).execute()
                for item in page.get("items", []):
                    try:
                        sub = json.loads(item.get("description") or "")
                        if _valid(sub):
                            subs[sub["endpoint"]] = sub
                    except ValueError:
                        continue
                page_token = page.get("nextPageToken")
                if not page_token:
                    break
            log.info("Loaded %d push subscription(s)", len(subs))
        except Exception:
            log.exception("Couldn't load push subscriptions; starting with an empty list")
        _subs = subs
    return _subs


def _valid(sub) -> bool:
    if not isinstance(sub, dict):
        return False
    endpoint, keys = sub.get("endpoint"), sub.get("keys")
    if not isinstance(endpoint, str) or not isinstance(keys, dict):
        return False
    if len(endpoint) > MAX_ENDPOINT_LENGTH or urlsplit(endpoint).scheme != "https":
        return False
    return all(isinstance(keys.get(k), str) and 0 < len(keys[k]) < 200 for k in ("p256dh", "auth"))


def _clean(sub: dict) -> dict:
    return {"endpoint": sub["endpoint"], "keys": {"p256dh": sub["keys"]["p256dh"], "auth": sub["keys"]["auth"]}}


def _save(sub: dict) -> None:
    service, cal_id = _get_store()
    from googleapiclient.errors import HttpError

    body = {
        "id": _entry_id(sub["endpoint"]),
        "summary": "subscriber",
        "description": json.dumps(sub, separators=(",", ":")),
        "start": {"date": "2000-01-01"},
        "end": {"date": "2000-01-02"},
        "transparency": "transparent",
    }
    try:
        service.events().insert(calendarId=cal_id, body=body).execute()
    except HttpError as exc:
        if exc.resp is not None and exc.resp.status == 409:
            service.events().update(calendarId=cal_id, eventId=body["id"], body=body).execute()
        else:
            raise


def _delete(endpoint: str) -> None:
    from googleapiclient.errors import HttpError

    service, cal_id = _get_store()
    try:
        service.events().delete(calendarId=cal_id, eventId=_entry_id(endpoint)).execute()
    except HttpError as exc:
        if exc.resp is None or exc.resp.status not in (404, 410):
            raise


def subscribe(sub) -> bool:
    """Remember a browser's push subscription. Returns False if it's malformed."""
    if not _valid(sub):
        return False
    sub = _clean(sub)
    with _lock:
        subs = _load()
        if subs.get(sub["endpoint"]) == sub:
            return True  # already known (the page re-sends it on every visit)
        if sub["endpoint"] not in subs and len(subs) >= MAX_SUBSCRIPTIONS:
            log.warning("Push subscriber limit reached; ignoring a new subscription")
            return True
        subs[sub["endpoint"]] = sub
    try:
        _save(sub)
    except Exception:
        log.exception("Couldn't save a push subscription (kept in memory)")
    return True


def unsubscribe(endpoint) -> None:
    if not isinstance(endpoint, str) or not endpoint:
        return
    with _lock:
        known = _load().pop(endpoint, None)
    if known:
        try:
            _delete(endpoint)
        except Exception:
            log.exception("Couldn't remove a push subscription from the store")


def subscriber_count() -> int:
    with _lock:
        return len(_load())


# ---------------------------------------------------------------------------
# Sending
# ---------------------------------------------------------------------------

def _fmt_when(start: datetime, end: datetime) -> str:
    def t(dt: datetime) -> str:
        return dt.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")
    return f"{start.strftime('%a %d %b').replace(' 0', ' ')} · {t(start)} – {t(end)}"


def _send_all(payload: dict) -> None:
    from pywebpush import WebPushException, webpush

    with _lock:
        targets = list(_load().values())
    if not targets:
        return
    claims = {"sub": config.PUBLIC_BASE_URL or "mailto:admin@example.com"}
    data = json.dumps(payload)
    sent = gone = 0
    for sub in targets:
        try:
            webpush(subscription_info=sub, data=data, vapid_private_key=config.VAPID_PRIVATE_KEY,
                    vapid_claims=dict(claims), ttl=60 * 60 * 24, timeout=10)
            sent += 1
        except WebPushException as exc:
            status = getattr(exc.response, "status_code", None)
            if status in (404, 410):  # the browser dropped this subscription
                unsubscribe(sub["endpoint"])
                gone += 1
            else:
                log.warning("Push to one device failed (status %s)", status)
        except Exception:
            log.exception("Push to one device failed")
    log.info("New-event push sent to %d device(s); %d expired subscription(s) removed", sent, gone)


def notify_new_event(event_id: str, title: str, label: str, start: datetime, end: datetime) -> None:
    """Send 'New <label>' to every subscribed device, in the background."""
    if not enabled():
        return
    import re

    dom_id = "ev-" + re.sub(r"[^A-Za-z0-9_-]", "", event_id)
    payload = {
        "title": f"New {label}",
        "body": f"{title}\n{_fmt_when(start, end)}",
        "url": f"/?view=agenda&date={start.date().isoformat()}#{dom_id}",
        "tag": dom_id,
    }
    threading.Thread(target=_send_all, args=(payload,), name="push-notify", daemon=True).start()
