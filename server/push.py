"""Phone notifications (Web Push): students' reminders and the teacher's messages.

A browser that allowed notifications hands the app a subscription (an address at the browser
maker's push service plus two keys). Sending means one signed HTTPS request to that address.
The signing key is made on first use and kept in the data folder, outside git.
"""
import base64
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from . import config, db
from .timeutil import now_ts

APP_NAME = "حلبة الكيمياء"
REMINDER_TEXT = "ميعادك جه. يلا نكمّل حل."
# Subscriptions are accepted only at the push services of the known browsers, so a made-up
# address cannot turn the server into a tool for calling other sites.
PUSH_HOSTS = ("fcm.googleapis.com", ".push.services.mozilla.com", ".notify.windows.com", ".push.apple.com")

_lock = threading.Lock()
_public_key: str | None = None


class PushError(Exception):
    """A request about notifications that cannot be done; the message says why."""


def _key_path():
    return config.DATA_DIR / "push_key.pem"


def _contact() -> str:
    """Who the push services may contact about this sender: HG_PUSH_CONTACT, else data/push_contact.txt."""
    if config.PUSH_CONTACT:
        return config.PUSH_CONTACT
    path = config.DATA_DIR / "push_contact.txt"
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    return "mailto:admin@example.com"


def public_key() -> str:
    """The key browsers subscribe with (base64url). Makes the key pair on first use."""
    global _public_key
    with _lock:
        if _public_key is None:
            from cryptography.hazmat.primitives import serialization
            from py_vapid import Vapid02

            path = _key_path()
            if path.exists():
                vapid = Vapid02.from_file(str(path))
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                vapid = Vapid02()
                vapid.generate_keys()
                vapid.save_key(str(path))
                print(f"PUSH: created the notifications signing key at {path}")
            raw = vapid.public_key.public_bytes(
                serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
            )
            _public_key = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
        return _public_key


def subscribe(conn, user_id: int, data: dict) -> None:
    endpoint = str(data.get("endpoint") or "")
    keys = data.get("keys") or {}
    p256dh, auth = str(keys.get("p256dh") or ""), str(keys.get("auth") or "")
    parts = urlsplit(endpoint)
    host = parts.hostname or ""
    if parts.scheme != "https" or not any(host == h or (h.startswith(".") and host.endswith(h)) for h in PUSH_HOSTS):
        raise PushError(f"عنوان الإشعارات من خدمة غير معروفة ({host or 'فارغ'})، فلم يُسجَّل الجهاز.")
    if not p256dh or not auth or len(endpoint) > 1000:
        raise PushError("بيانات تسجيل الإشعارات ناقصة (endpoint أو keys). اقفل الإشعارات وفعّلها من جديد.")
    # One device follows whoever is signed in on it now.
    conn.execute(
        "INSERT INTO push_subs(endpoint, user_id, p256dh, auth, ts) VALUES(?,?,?,?,?) "
        "ON CONFLICT(endpoint) DO UPDATE SET user_id=excluded.user_id, p256dh=excluded.p256dh, auth=excluded.auth",
        (endpoint, user_id, p256dh, auth, now_ts()),
    )


def unsubscribe(conn, user_id: int, endpoint: str) -> None:
    conn.execute("DELETE FROM push_subs WHERE endpoint=? AND user_id=?", (endpoint, user_id))


def _deliver(sub, payload: str) -> str:
    """Send one notification. Returns "ok", "gone" (the device dropped its subscription) or "fail"."""
    from pywebpush import WebPushException, webpush

    public_key()  # makes sure the key file exists
    try:
        webpush(
            subscription_info={"endpoint": sub["endpoint"], "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}},
            data=payload, vapid_private_key=str(_key_path()), vapid_claims={"sub": _contact()},
            ttl=6 * 3600, timeout=10,
        )
        return "ok"
    except WebPushException as exc:
        status = exc.response.status_code if exc.response is not None else None
        if status in (404, 410):
            return "gone"
        print(f"PUSH: delivery failed for user {sub['user_id']} (HTTP {status}): {exc}")
    except Exception as exc:  # network down, DNS, timeout
        print(f"PUSH: delivery failed for user {sub['user_id']}: {type(exc).__name__}: {exc}")
    return "fail"


def send_now(conn, user_ids, title: str, body: str) -> int:
    """Notify every device of these users (None: every device). Returns the devices reached."""
    if user_ids is None:
        subs = conn.execute("SELECT * FROM push_subs").fetchall()
    else:
        ids = list(user_ids)
        if not ids:
            return 0
        subs = conn.execute(f"SELECT * FROM push_subs WHERE user_id IN ({','.join('?' * len(ids))})", ids).fetchall()
    if not subs:
        return 0
    payload = json.dumps({"title": title, "body": body}, ensure_ascii=False)
    with ThreadPoolExecutor(max_workers=min(16, len(subs))) as pool:
        results = list(pool.map(lambda s: _deliver(s, payload), subs))
    for sub, result in zip(subs, results):
        if result == "gone":
            conn.execute("DELETE FROM push_subs WHERE endpoint=?", (sub["endpoint"],))
    return results.count("ok")


def send_later(user_ids, title: str, body: str, broadcast_id: int | None = None) -> None:
    """Send in the background so the request that asked for it answers at once."""
    def work():
        conn = db.connect()
        try:
            reached = send_now(conn, user_ids, title, body)
            if broadcast_id is not None:
                conn.execute("UPDATE broadcasts SET devices=? WHERE id=?", (reached, broadcast_id))
        finally:
            conn.close()

    threading.Thread(target=work, daemon=True).start()


def set_reminder(conn, user_id: int, minutes: int) -> int | None:
    """One reminder per student; 0 minutes cancels it. Returns when it is due."""
    if minutes == 0:
        conn.execute("DELETE FROM reminders WHERE user_id=?", (user_id,))
        return None
    if not 1 <= minutes <= config.REMINDER_MAX_MINUTES:
        raise PushError(f"مدة التذكير لازم تكون من دقيقة إلى {config.REMINDER_MAX_MINUTES} دقيقة، والمكتوب {minutes}.")
    due = now_ts() + minutes * 60
    conn.execute(
        "INSERT INTO reminders(user_id, due_ts) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET due_ts=excluded.due_ts",
        (user_id, due),
    )
    return due


def run_due(conn, now: int | None = None) -> int:
    """Fire every reminder whose time has come: a line under the bell and a phone notification."""
    now = now if now is not None else now_ts()
    rows = conn.execute("SELECT user_id FROM reminders WHERE due_ts<=?", (now,)).fetchall()
    for row in rows:
        conn.execute("DELETE FROM reminders WHERE user_id=?", (row["user_id"],))
        conn.execute(
            "INSERT INTO notifications(user_id, kind, text, ts) VALUES(?,?,?,?)",
            (row["user_id"], "reminder", REMINDER_TEXT, now),
        )
        send_now(conn, [row["user_id"]], APP_NAME, REMINDER_TEXT)
    return len(rows)


def broadcast(conn, text: str) -> dict:
    """The teacher's message: under every student's bell now, on their phones in the background."""
    text = text.strip()
    if not 5 <= len(text) <= config.BROADCAST_MAX_CHARS:
        raise PushError(f"الرسالة لازم تكون من 5 إلى {config.BROADCAST_MAX_CHARS} حرف، وطولها الآن {len(text)}.")
    now = now_ts()
    students = conn.execute(
        "INSERT INTO notifications(user_id, kind, text, ts) SELECT id, 'teacher', ?, ? FROM users WHERE role != 'teacher'",
        (text, now),
    ).rowcount
    broadcast_id = conn.execute(
        "INSERT INTO broadcasts(text, ts, students) VALUES(?,?,?)", (text, now, students)
    ).lastrowid
    ids = [r["user_id"] for r in conn.execute(
        "SELECT DISTINCT s.user_id FROM push_subs s JOIN users u ON u.id=s.user_id WHERE u.role != 'teacher'")]
    send_later(ids, "رسالة من المدرس", text, broadcast_id)
    return {"ok": True, "students": students}


def teacher_view(conn) -> dict:
    row = conn.execute(
        "SELECT COUNT(DISTINCT s.user_id) AS students, COUNT(*) AS devices FROM push_subs s "
        "JOIN users u ON u.id=s.user_id WHERE u.role != 'teacher'").fetchone()
    return {
        "students": row["students"], "devices": row["devices"], "max_chars": config.BROADCAST_MAX_CHARS,
        "rows": [dict(r) for r in conn.execute("SELECT id, text, ts, students, devices FROM broadcasts ORDER BY id DESC LIMIT 20")],
    }


def start_scheduler(stop: threading.Event) -> None:
    """Check for due reminders every few seconds until `stop` is set."""
    def loop():
        while not stop.wait(config.REMINDER_CHECK_SECONDS):
            conn = db.connect()
            try:
                run_due(conn)
            except Exception as exc:
                print(f"PUSH: the reminders check failed: {type(exc).__name__}: {exc}")
            finally:
                conn.close()

    threading.Thread(target=loop, daemon=True).start()
