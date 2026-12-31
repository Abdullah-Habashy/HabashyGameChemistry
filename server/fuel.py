"""Reserve fuel: up to three lines a student writes to remind themselves why they study.

The lines are the student's own. They are shown back to that student at three moments (the first
time the play page opens in a day, after a run of wrong answers, and on pausing), one line at a
time in turn. No other student sees them and they are on no board; only the teacher reads them.
"""
import sqlite3

from . import config
from .timeutil import day_key, now_ts, today

MOMENTS = ("day", "wrong", "pause", "dev")


class FuelError(Exception):
    """A problem the student can act on; the message is shown to them as is."""


def _clean(text) -> str:
    return " ".join(str(text or "").split())


def phrases(conn: sqlite3.Connection, user_id: int) -> list[str]:
    return [r["text"] for r in conn.execute("SELECT text FROM fuel WHERE user_id=? ORDER BY id", (user_id,))]


def view(conn: sqlite3.Connection, user) -> dict | None:
    """What the student's own screens need; None for the teacher, who has no lines."""
    if user["role"] == "teacher":
        return None
    return {
        "phrases": phrases(conn, user["id"]),
        "asked": bool(user["fuel_asked"]),
        "first_today": user["fuel_day"] != day_key(today()),
        "presets": list(config.FUEL_PRESETS),
        "max": config.FUEL_MAX,
        "chars": config.FUEL_CHARS,
        "wrong_run": config.FUEL_WRONG_RUN,
    }


def save(conn: sqlite3.Connection, user, texts) -> list[str]:
    """Replace the student's lines with this list. An empty list removes them all.

    On the first save the day's card counts as shown: the student has just read their own words.
    """
    user_id = user["id"]
    if not isinstance(texts, list):
        raise FuelError("الجمل لازم تتبعت كقايمة. اقفل الشاشة وافتحها تاني.")
    kept: list[str] = []
    for raw in texts:
        text = _clean(raw)
        if not text or text in kept:
            continue
        if len(text) > config.FUEL_CHARS:
            raise FuelError(f"الجملة دي {len(text)} حرف، والحد الأقصى {config.FUEL_CHARS} حرف: «{text[:30]}…». قصّرها شوية.")
        kept.append(text)
    if len(kept) > config.FUEL_MAX:
        raise FuelError(f"الحد الأقصى {config.FUEL_MAX} جمل، وأنت بعتّ {len(kept)}. امسح واحدة الأول.")
    conn.execute("DELETE FROM fuel WHERE user_id=?", (user_id,))
    conn.executemany("INSERT INTO fuel(user_id, text, ts) VALUES (?, ?, ?)", [(user_id, t, now_ts()) for t in kept])
    if not user["fuel_asked"]:
        conn.execute("UPDATE users SET fuel_day=? WHERE id=?", (day_key(today()), user_id))
    conn.execute("UPDATE users SET fuel_asked=1 WHERE id=?", (user_id,))
    return kept


def skip(conn: sqlite3.Connection, user_id: int) -> None:
    """The student pressed "later": the first screen does not come back by itself."""
    conn.execute("UPDATE users SET fuel_asked=1 WHERE id=?", (user_id,))


def show(conn: sqlite3.Connection, user, moment: str) -> str:
    """The line to show now, or "" when there is nothing to show. Each call moves the turn on."""
    if moment not in MOMENTS:
        raise FuelError(f"موقف غير معروف لجملة البنزين: {moment!r}. المتاح: {', '.join(MOMENTS)}.")
    mine = phrases(conn, user["id"])
    if not mine:
        return ""
    day = day_key(today())
    if moment == "day":
        if user["fuel_day"] == day:
            return ""
        conn.execute("UPDATE users SET fuel_day=? WHERE id=?", (day, user["id"]))
    text = mine[user["fuel_turn"] % len(mine)]
    conn.execute("UPDATE users SET fuel_turn=? WHERE id=?", ((user["fuel_turn"] + 1) % len(mine), user["id"]))
    return text


def reset(conn: sqlite3.Connection, user_id: int) -> None:
    """Developer link: bring the first screen and the day's first card back for this account."""
    conn.execute("UPDATE users SET fuel_asked=0, fuel_day='' WHERE id=?", (user_id,))


def for_users(conn: sqlite3.Connection, user_ids) -> dict[int, list[str]]:
    """The teacher's view: each student's lines, by student id."""
    ids = sorted({int(i) for i in user_ids})
    out: dict[int, list[str]] = {}
    for start in range(0, len(ids), 500):
        part = ids[start:start + 500]
        marks = ",".join("?" * len(part))
        for r in conn.execute(f"SELECT user_id, text FROM fuel WHERE user_id IN ({marks}) ORDER BY id", part):
            out.setdefault(r["user_id"], []).append(r["text"])
    return out
