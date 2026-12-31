"""Students coming from the teaching platform: their lesson's own address proves who they are.

The platform opens a SCORM lesson at .../scorm/<payload>.<signature>/index.html, where the payload is
"lesson.package.student.0.item.expiry" and only the platform can sign it. We ask the platform for that same
address: it answers 200 only when the signature is real and the time has not run out, so a changed student
number is refused. Nothing but the student's number and name is taken; every score stays here.
"""
import base64
import html
import json
import re
import sqlite3
import urllib.error
import urllib.request

from . import camp, config
from .timeutil import now_ts

_PASS_RE = re.compile(r"^([A-Za-z0-9_-]{8,120})\.([A-Za-z0-9_-]{20,120})$")
_REOPEN = "افتح درس «حلبة الكيمياء» من المنصة تاني."


class PlatformError(Exception):
    """A platform sign-in problem that should be shown to the student as is."""


def _read_pass(lesson_pass: str) -> dict:
    match = _PASS_RE.match(lesson_pass or "")
    try:
        text = base64.urlsafe_b64decode(match[1] + "=" * (-len(match[1]) % 4)).decode("ascii")
        _lesson, _package, student, _unit, item, expires = (int(part) for part in text.split("."))
    except (TypeError, ValueError):
        raise PlatformError(f"رابط الدخول ناقص أو متغيّر. {_REOPEN}") from None
    return {"student": student, "item": item, "expires": expires}


def _fetch_lesson(lesson_pass: str) -> str:
    """The lesson page as the platform serves it for this pass; its answer is the proof of identity."""
    request = urllib.request.Request(
        f"{config.PLATFORM_LESSON_URL}/{lesson_pass}/index.html", headers={"User-Agent": "chemistry-game"})
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:
            return answer.read(500_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403, 404):
            raise PlatformError(f"المنصة رفضت رابط الدخول: وقته خلص أو اتغيّر. {_REOPEN}") from None
        raise PlatformError(f"المنصة ردّت بخطأ رقم {exc.code} وإحنا بنتأكد من حسابك. جرّب تاني بعد دقيقة.") from None
    except OSError:
        raise PlatformError("السيرفر مش قادر يوصل للمنصة دلوقتي عشان يتأكد من حسابك. جرّب تاني بعد دقيقة.") from None


def _confirmed_name(name: str, page: str, student: int) -> str:
    """The name the lesson showed, only if the platform's own page carries it too."""
    name = re.sub(r"\s+", " ", str(name or "")).strip()
    forms = {name, html.escape(name), json.dumps(name)[1:-1], json.dumps(name, ensure_ascii=False)[1:-1]}
    if len(name) >= 3 and any(form in re.sub(r"[ \t]+", " ", page) for form in forms):
        return name[:40]
    print(f"WARNING: platform student {student}: the name was not found in the lesson page, using the number instead")
    return f"طالب {student}"


def enter(conn: sqlite3.Connection, lesson_pass: str, name: str) -> int:
    """Check the pass with the platform and return the student's user id here, creating it the first time."""
    who = _read_pass(lesson_pass)
    if who["item"] not in config.PLATFORM_ITEMS:
        raise PlatformError(f"الدرس ده (رقم {who['item']}) مش مربوط بالحلبة. ادخل من درس «حلبة الكيمياء» في كورس المعسكر.")
    if who["expires"] <= now_ts():
        raise PlatformError(f"وقت رابط الدخول خلص. {_REOPEN}")
    name = _confirmed_name(name, _fetch_lesson(lesson_pass), who["student"])
    conn.execute(
        "INSERT INTO users(name, phone, pw_hash, role, created_ts, platform_id) VALUES(?,?,'none','student',?,?) "
        "ON CONFLICT(platform_id) DO UPDATE SET name = excluded.name",
        (name, f"منصة {who['student']}", now_ts(), who["student"]),
    )
    user = conn.execute("SELECT id, batch FROM users WHERE platform_id=?", (who["student"],)).fetchone()
    batch = config.PLATFORM_ITEMS[who["item"]]
    if batch and not user["batch"]:  # the course decides the batch once; later moves are the teacher's
        camp.set_by_teacher(conn, user["id"], batch)
    return user["id"]


# ---------------------------------------------------------------- small things the lesson frame cannot store

_KEY_RE = re.compile(r"^hg_(sound|pause_\d{1,12})$")
KEEP_CHARS = 20_000


def keep(conn: sqlite3.Connection, user_id: int, key, value) -> None:
    if not isinstance(key, str) or not _KEY_RE.match(key):
        raise PlatformError(f"الطلب غير صحيح: مفتاح حفظ غير معروف {key!r}.")
    if value is None:
        conn.execute("DELETE FROM kept WHERE user_id=? AND key=?", (user_id, key))
        return
    if not isinstance(value, str) or len(value) > KEEP_CHARS:
        raise PlatformError(f"الطلب غير صحيح: القيمة لازم تكون نصًا أقصر من {KEEP_CHARS} حرف.")
    conn.execute("INSERT INTO kept(user_id, key, value) VALUES(?,?,?) "
                 "ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value", (user_id, key, value))


def kept(conn: sqlite3.Connection, user_id: int) -> dict:
    return {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM kept WHERE user_id=?", (user_id,))}
