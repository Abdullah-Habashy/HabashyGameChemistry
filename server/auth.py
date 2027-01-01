"""Accounts: registration, password hashing, sessions and a login attempt limiter."""
import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time

from . import config
from .timeutil import now_ts

_ITERATIONS = 200_000
_PHONE_RE = re.compile(r"^01[0125]\d{8}$")
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

_FAIL_LIMIT = 8
_FAIL_WINDOW = 15 * 60
_failures: dict[str, list[float]] = {}
_failures_lock = threading.Lock()


class AuthError(Exception):
    """A problem the student can fix; the message is shown to them as is."""


def normalize_phone(phone: str) -> str:
    phone = re.sub(r"[\s\-]", "", (phone or "").translate(_ARABIC_DIGITS))
    if phone.startswith("+20"):
        phone = "0" + phone[3:]
    elif phone.startswith("20") and len(phone) == 12:
        phone = "0" + phone[2:]
    return phone


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _ITERATIONS)
    return f"pbkdf2${_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iterations, salt_hex, digest_hex = stored.split("$")
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations))
    except ValueError:
        return False
    return hmac.compare_digest(digest.hex(), digest_hex)


# The number to show for a student: the one a platform student typed, otherwise the one the account was made with.
PHONE_SQL = "COALESCE(NULLIF(contact_phone, ''), phone)"
_BAD_PHONE = "رقم الموبايل غير صحيح: لازم 11 رقمًا ويبدأ بـ 010 أو 011 أو 012 أو 015."


def shown_phone(user) -> str:
    """The student's own number, or "" while there is none (a guest, or a platform student who has not typed it)."""
    if user["role"] == "guest":
        return ""
    return user["contact_phone"] if user["platform_id"] is not None else user["phone"]


def set_contact_phone(conn: sqlite3.Connection, user, phone: str) -> str:
    """A platform student's number, for contact only: it opens no account, so it is never checked against others."""
    if user["platform_id"] is None:
        raise AuthError("رقمك هو نفسه رقم الدخول بتاع حسابك، فمش بيتغيّر من هنا.")
    phone = normalize_phone(phone)
    if not _PHONE_RE.match(phone):
        raise AuthError(_BAD_PHONE)
    conn.execute("UPDATE users SET contact_phone=? WHERE id=?", (phone, user["id"]))
    return phone


def _checked(name: str, phone: str, password: str) -> tuple[str, str]:
    """The cleaned name and phone, or an AuthError naming what to fix."""
    name = re.sub(r"\s+", " ", (name or "")).strip()
    phone = normalize_phone(phone)
    if len(name) < 5 or " " not in name:
        raise AuthError("اكتب اسمك ثنائيًا على الأقل (الاسم واسم الأب).")
    if len(name) > 40:
        raise AuthError("الاسم طويل جدًا: الحد الأقصى 40 حرفًا.")
    if not _PHONE_RE.match(phone):
        raise AuthError(_BAD_PHONE)
    if len(password or "") < 6:
        raise AuthError("كلمة السر قصيرة: لازم 6 حروف أو أرقام على الأقل.")
    return name, phone


_TAKEN = "رقم الموبايل ده مسجّل قبل كده. ادخل بحسابك من تبويب «دخول»."


def create_user(conn: sqlite3.Connection, name: str, phone: str, password: str, role: str = "student") -> int:
    name, phone = _checked(name, phone, password)
    try:
        cur = conn.execute(
            "INSERT INTO users(name, phone, pw_hash, role, created_ts) VALUES(?,?,?,?,?)",
            (name, phone, hash_password(password), role, now_ts()),
        )
    except sqlite3.IntegrityError:
        raise AuthError(_TAKEN) from None
    return cur.lastrowid


def create_guest(conn: sqlite3.Connection) -> int:
    """A visitor who skipped sign-up: solves questions, stays off the boards, cannot log in again."""
    cur = conn.execute(
        "INSERT INTO users(name, phone, pw_hash, role, created_ts) VALUES(?,?,?,?,?)",
        ("زائر", f"guest-{secrets.token_hex(8)}", "none", "guest", now_ts()),
    )
    return cur.lastrowid


def upgrade_guest(conn: sqlite3.Connection, user_id: int, name: str, phone: str, password: str) -> None:
    """Turn a guest into a student account, keeping everything they solved."""
    name, phone = _checked(name, phone, password)
    try:
        conn.execute(
            "UPDATE users SET name=?, phone=?, pw_hash=?, role='student' WHERE id=? AND role='guest'",
            (name, phone, hash_password(password), user_id),
        )
    except sqlite3.IntegrityError:
        raise AuthError(_TAKEN) from None


def login(conn: sqlite3.Connection, phone: str, password: str) -> int:
    phone = normalize_phone(phone)
    now = time.time()
    with _failures_lock:
        recent = [t for t in _failures.get(phone, []) if now - t < _FAIL_WINDOW]
        _failures[phone] = recent
        if len(recent) >= _FAIL_LIMIT:
            wait = int((_FAIL_WINDOW - (now - recent[0])) / 60) + 1
            raise AuthError(f"محاولات دخول خاطئة كثيرة على الرقم ده. حاول تاني بعد {wait} دقيقة.")
    row = conn.execute("SELECT id, pw_hash FROM users WHERE phone=?", (phone,)).fetchone()
    if row is None:
        raise AuthError("مفيش حساب بالرقم ده. اتأكد من الرقم. لو أنت طالب على المنصة، ادخل من درس «سباق الكيمياء» هناك.")
    if not verify_password(password or "", row["pw_hash"]):
        with _failures_lock:
            _failures.setdefault(phone, []).append(now)
        raise AuthError("كلمة السر غير صحيحة.")
    with _failures_lock:
        _failures.pop(phone, None)
    return row["id"]


def new_session(conn: sqlite3.Connection, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = now_ts()
    conn.execute("DELETE FROM sessions WHERE expires_ts < ?", (now,))
    conn.execute(
        "INSERT INTO sessions(token, user_id, expires_ts) VALUES(?,?,?)",
        (token, user_id, now + config.SESSION_DAYS * 86400),
    )
    return token


def user_for_token(conn: sqlite3.Connection, token: str | None):
    if not token:
        return None
    return conn.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token=? AND s.expires_ts > ?",
        (token, now_ts()),
    ).fetchone()
