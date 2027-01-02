"""Leaderboards, chapter titles, the hall of champions and the teacher report."""
import json
import threading
import time
from datetime import timedelta

from . import camp, config, fuel
from .auth import PHONE_SQL
from .game import GameError, current_streak, total_points
from .timeutil import day_key, month_key, now_ts, period_keys, previous_months, today, week_key, week_start

_cache: dict = {}
_cache_lock = threading.Lock()


def _cached(key, seconds: float, build):
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < seconds:
            return hit[1]
    value = build()
    with _cache_lock:
        _cache[key] = (now, value)
    return value


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


_ORDER = "c.correct DESC, c.updated_ts ASC, c.user_id ASC"


def _with_cars(conn, rows: list[dict]) -> list[dict]:
    """Add to each board row the student's highest streak badge (a car) and total points, which give the title."""
    ids = [r["user_id"] for r in rows]
    best: dict[int, int] = {}
    points: dict[int, float] = {}
    if ids:
        marks = ",".join("?" * len(ids))
        for b in conn.execute(f"SELECT user_id, code FROM badges WHERE code LIKE 'streak%' AND user_id IN ({marks})", ids):
            days = int(b["code"][6:])
            best[b["user_id"]] = max(days, best.get(b["user_id"], 0))
        points = {c["user_id"]: c["correct"] for c in conn.execute(
            f"SELECT user_id, correct FROM counts WHERE ptype='a' AND user_id IN ({marks})", ids)}
    for r in rows:
        r["car"] = best.get(r["user_id"])
        r["points"] = points.get(r["user_id"], 0)
    return rows


def _top(conn, ptype: str, pkey: str, limit: int) -> list[dict]:
    rows = conn.execute(
        "SELECT u.id, u.name, u.streak, u.last_goal_day, c.correct FROM counts c JOIN users u ON u.id = c.user_id "
        f"WHERE c.ptype=? AND c.pkey=? AND u.role='student' ORDER BY {_ORDER} LIMIT ?",
        (ptype, pkey, limit),
    ).fetchall()
    return _with_cars(conn, [
        {"rank": i + 1, "user_id": r["id"], "name": r["name"], "correct": r["correct"], "streak": current_streak(r)}
        for i, r in enumerate(rows)
    ])


def period_board(conn, ptype: str, user_id: int) -> dict:
    if ptype not in ("d", "w", "m", "a"):
        raise ValueError(f"unknown board period: {ptype!r}")
    pkey = period_keys(today())[ptype]
    rows = _cached(("top", ptype, pkey), config.BOARD_CACHE_SECONDS, lambda: _top(conn, ptype, pkey, config.BOARD_SIZE))
    return {"period": ptype, "rows": rows, "me": my_rank(conn, ptype, pkey, user_id), "points": total_points(conn, user_id)}


def my_rank(conn, ptype: str, pkey: str, user_id: int) -> dict:
    mine = conn.execute(
        "SELECT correct, updated_ts FROM counts WHERE user_id=? AND ptype=? AND pkey=?", (user_id, ptype, pkey)
    ).fetchone()
    if mine is None:
        last = conn.execute(
            "SELECT COUNT(*) AS n FROM counts c JOIN users u ON u.id=c.user_id "
            "WHERE c.ptype=? AND c.pkey=? AND u.role='student'",
            (ptype, pkey),
        ).fetchone()["n"]
        return {"rank": None, "correct": 0, "players": last}
    ahead_sql = (
        "c.ptype=? AND c.pkey=? AND u.role='student' AND (c.correct > ? OR (c.correct = ? AND "
        "(c.updated_ts < ? OR (c.updated_ts = ? AND c.user_id < ?))))"
    )
    args = (ptype, pkey, mine["correct"], mine["correct"], mine["updated_ts"], mine["updated_ts"], user_id)
    ahead = conn.execute(
        f"SELECT COUNT(*) AS n FROM counts c JOIN users u ON u.id=c.user_id WHERE {ahead_sql}", args
    ).fetchone()["n"]
    result = {"rank": ahead + 1, "correct": mine["correct"]}
    if ahead:
        above = conn.execute(
            f"SELECT u.name, c.correct FROM counts c JOIN users u ON u.id=c.user_id WHERE {ahead_sql} "
            "ORDER BY c.correct ASC, c.updated_ts DESC, c.user_id DESC LIMIT 1",
            args,
        ).fetchone()
        result["above"] = {"name": above["name"], "need": above["correct"] - mine["correct"] + 1}
    return result


def accuracy_board(conn, user_id: int) -> dict:
    def build():
        rows = conn.execute(
            "SELECT id, name, first_attempts, first_correct FROM users WHERE role='student' AND first_attempts >= ? "
            "ORDER BY first_correct * 1.0 / first_attempts DESC, first_attempts DESC, id ASC LIMIT ?",
            (config.ACCURACY_MIN, config.BOARD_SIZE),
        ).fetchall()
        return _with_cars(conn, [
            {"rank": i + 1, "user_id": r["id"], "name": r["name"], "attempts": r["first_attempts"],
             "percent": round(100 * r["first_correct"] / r["first_attempts"], 1)}
            for i, r in enumerate(rows)
        ])

    me = conn.execute("SELECT first_attempts, first_correct FROM users WHERE id=?", (user_id,)).fetchone()
    mine: dict = {"attempts": me["first_attempts"], "min": config.ACCURACY_MIN, "rank": None, "percent": None}
    if me["first_attempts"]:
        mine["percent"] = round(100 * me["first_correct"] / me["first_attempts"], 1)
    if me["first_attempts"] >= config.ACCURACY_MIN:
        ratio = me["first_correct"] / me["first_attempts"]
        mine["rank"] = 1 + conn.execute(
            "SELECT COUNT(*) AS n FROM users WHERE role='student' AND first_attempts >= ? AND id != ? AND "
            "(first_correct * 1.0 / first_attempts > ? OR (first_correct * 1.0 / first_attempts = ? AND "
            "(first_attempts > ? OR (first_attempts = ? AND id < ?))))",
            (config.ACCURACY_MIN, user_id, ratio, ratio, me["first_attempts"], me["first_attempts"], user_id),
        ).fetchone()["n"]
    return {"rows": _cached(("accuracy",), config.BOARD_CACHE_SECONDS, build), "me": mine}


def combo_board(conn, user_id: int) -> dict:
    def build():
        rows = conn.execute(
            "SELECT id, name, best_combo FROM users WHERE role='student' AND best_combo > 0 "
            "ORDER BY best_combo DESC, best_combo_ts ASC, id ASC LIMIT ?",
            (config.BOARD_SIZE,),
        ).fetchall()
        return _with_cars(conn, [{"rank": i + 1, "user_id": r["id"], "name": r["name"], "best": r["best_combo"]} for i, r in enumerate(rows)])

    me = conn.execute("SELECT combo, best_combo FROM users WHERE id=?", (user_id,)).fetchone()
    return {"rows": _cached(("combo",), config.BOARD_CACHE_SECONDS, build),
            "me": {"combo": me["combo"], "best": me["best_combo"]}}


def titles_board(conn, user_id: int) -> list[dict]:
    result = []
    for ch in conn.execute(
        "SELECT * FROM chapters c WHERE EXISTS (SELECT 1 FROM questions q WHERE q.chapter_id = c.id AND q.active = 1) "
        "ORDER BY sort, id"
    ).fetchall():
        holder = conn.execute(
            "SELECT u.id, u.name, t.since_ts, uc.correct FROM titles t JOIN users u ON u.id = t.user_id "
            "JOIN user_chapter uc ON uc.user_id = t.user_id AND uc.chapter_id = t.chapter_id WHERE t.chapter_id=?",
            (ch["id"],),
        ).fetchone()
        mine = conn.execute(
            "SELECT correct FROM user_chapter WHERE user_id=? AND chapter_id=?", (user_id, ch["id"])
        ).fetchone()
        my_correct = mine["correct"] if mine else 0
        item = {"chapter_id": ch["id"], "chapter": ch["name"], "title": ch["title"], "holder": None,
                "my_correct": my_correct, "min": config.TITLE_MIN}
        if holder:
            item["holder"] = {"user_id": holder["id"], "name": holder["name"], "correct": holder["correct"],
                              "since_ts": holder["since_ts"], "is_me": holder["id"] == user_id}
            item["need"] = 0 if holder["id"] == user_id else holder["correct"] - my_correct + 1
        else:
            item["need"] = max(config.TITLE_MIN - my_correct, 0)
        result.append(item)
    return result


def hall(conn) -> dict:
    def winner(ptype, pkey):
        rows = _top(conn, ptype, pkey, 1)
        return rows[0] if rows else None

    def build():
        d = today()
        days = [day_key(d - timedelta(days=i)) for i in range(1, 8)]
        weeks = [week_key(week_start(d) - timedelta(days=7 * i)) for i in range(1, 5)]
        months = previous_months(d, 6)
        out = {}
        for name, ptype, keys in (("days", "d", days), ("weeks", "w", weeks), ("months", "m", months)):
            out[name] = []
            for key in keys:
                top = winner(ptype, key)
                if top:
                    out[name].append({"key": key, "name": top["name"], "user_id": top["user_id"], "correct": top["correct"]})
        out["current"] = {
            "day": winner("d", day_key(d)), "week": winner("w", week_key(d)), "month": winner("m", month_key(d)),
        }
        return out

    return _cached(("hall", day_key(today())), 60, build)


def profile(conn, user) -> dict:
    uid = user["id"]
    d = today()
    keys = period_keys(d)
    today_answers = conn.execute(
        "SELECT answers FROM day_activity WHERE user_id=? AND day=?", (uid, keys["d"])
    ).fetchone()
    # Questions solved, not points: a timed answer is worth more than one point on the boards.
    solved = conn.execute("SELECT COALESCE(SUM(correct), 0) AS correct FROM user_chapter WHERE user_id=?", (uid,)).fetchone()
    chapters = conn.execute(
        "SELECT c.id, c.name, c.title, c.locked, "
        "(SELECT COUNT(*) FROM questions q WHERE q.chapter_id = c.id AND q.active = 1) AS total, "
        "COALESCE(uc.correct, 0) AS correct, COALESCE(uc.attempted, 0) AS attempted, "
        "(SELECT COUNT(*) FROM user_question uq JOIN questions q ON q.id = uq.question_id "
        " WHERE uq.user_id = ? AND uq.in_notebook = 1 AND q.chapter_id = c.id AND q.active = 1) AS mistakes, "
        "(t.user_id = ?) AS holds_title "
        "FROM chapters c LEFT JOIN user_chapter uc ON uc.chapter_id = c.id AND uc.user_id = ? "
        "LEFT JOIN titles t ON t.chapter_id = c.id ORDER BY c.sort, c.id",
        (uid, uid, uid),
    ).fetchall()
    chapters = [c for c in chapters if c["total"]]  # a chapter with no questions yet stays hidden
    allowed = camp.open_pairs(conn, uid)
    opening = camp.opening_dates(conn, user["batch"]) if allowed is not None and user["batch"] in camp.BATCHES else {}

    def chapter_view(c) -> dict:
        out = dict(c) | {"holds_title": bool(c["holds_title"]), "locked": bool(c["locked"]), "opens": ""}
        if allowed is not None and not any(ch == c["id"] for ch, _lesson in allowed):
            # Closed by the camp schedule until the day of its first topic.
            first = min((d for (ch, _lesson), d in opening.items() if ch == c["id"]), default=None)
            out["locked"], out["opens"] = True, camp.short_label(first) if first else ""
        return out
    return {
        "id": uid,
        "name": user["name"],
        "role": user["role"],
        "today_answers": today_answers["answers"] if today_answers else 0,
        "daily_goal": config.DAILY_GOAL,
        "streak": current_streak(user),
        "best_streak": user["best_streak"],
        "goal_met_today": user["last_goal_day"] == keys["d"],
        "combo": user["combo"],
        "best_combo": user["best_combo"],
        "solved": solved["correct"] if solved else 0,
        "first_attempts": user["first_attempts"],
        "accuracy": round(100 * user["first_correct"] / user["first_attempts"], 1) if user["first_attempts"] else None,
        "mistakes": sum(c["mistakes"] for c in chapters if not c["locked"]),
        "chapters": [chapter_view(c) for c in chapters],
        "badges": [dict(b) for b in conn.execute(
            "SELECT code, label, ts FROM badges WHERE user_id=? ORDER BY ts DESC", (uid,))],
        "unread": conn.execute(
            "SELECT COUNT(*) AS n FROM notifications WHERE user_id=? AND is_read=0", (uid,)).fetchone()["n"],
        "rank_today": my_rank(conn, "d", keys["d"], uid),
        "rank_week": my_rank(conn, "w", keys["w"], uid),
        "camp": camp.view(conn, user),
        "dev_today": user["dev_today"],
        "fuel": fuel.view(conn, user),
        "timed_seconds": config.TIMED_SECONDS,
        "timed_points": config.TIMED_POINTS,
        "points": total_points(conn, uid),
        "ranks": config.RANKS,
        "rank_signs": config.RANK_SIGNS,
        "next_streak_badge": next((m for m in sorted(config.STREAK_MILESTONES) if m > current_streak(user)), None),
    }


# ---------------------------------------------------------------- teacher report

def teacher_overview(conn) -> dict:
    day = day_key(today())
    one = lambda sql, *a: conn.execute(sql, a).fetchone()[0]  # noqa: E731
    chapters = conn.execute(
        "SELECT c.id, c.name, c.locked, "
        "(SELECT COUNT(*) FROM questions q WHERE q.chapter_id=c.id AND q.active=1) AS questions, "
        "COUNT(a.id) AS attempts, COALESCE(SUM(a.is_correct), 0) AS correct "
        "FROM chapters c LEFT JOIN questions q ON q.chapter_id = c.id "
        "LEFT JOIN attempts a ON a.question_id = q.id AND a.is_first = 1 "
        "GROUP BY c.id ORDER BY c.sort, c.id"
    ).fetchall()
    return {
        "students": one("SELECT COUNT(*) FROM users WHERE role='student'"),
        "active_today": one("SELECT COUNT(*) FROM day_activity WHERE day=?", day),
        "answers_today": one("SELECT COALESCE(SUM(answers), 0) FROM day_activity WHERE day=?", day),
        "goal_today": one("SELECT COUNT(*) FROM users WHERE last_goal_day=?", day),
        "questions": one("SELECT COUNT(*) FROM questions WHERE active=1"),
        "attempts": one("SELECT COUNT(*) FROM attempts"),
        "open_reports": one("SELECT COUNT(*) FROM reports WHERE status='open'"),
        "open_feedback": one("SELECT COUNT(*) FROM feedback WHERE status='open'"),
        "camp": camp.teacher_counts(conn) if camp.on() else None,
        "chapters": [
            dict(c) | {"percent": round(100 * c["correct"] / c["attempts"], 1) if c["attempts"] else None,
                       "locked": bool(c["locked"])}
            for c in chapters if c["questions"]
        ],
    }


def teacher_hardest(conn, chapter_id: int | None, min_attempts: int = 5, limit: int = 30) -> list[dict]:
    chapter_sql = " AND q.chapter_id = ?" if chapter_id else ""
    params = ([chapter_id] if chapter_id else []) + [min_attempts, limit]
    rows = conn.execute(
        "SELECT q.id, q.text, q.lesson, q.options, q.correct, c.name AS chapter, COUNT(*) AS attempts, "
        "SUM(a.is_correct) AS right FROM attempts a JOIN questions q ON q.id = a.question_id "
        f"JOIN chapters c ON c.id = q.chapter_id WHERE a.is_first = 1 AND q.active = 1{chapter_sql} "
        "GROUP BY q.id HAVING COUNT(*) >= ? ORDER BY SUM(a.is_correct) * 1.0 / COUNT(*) ASC, COUNT(*) DESC LIMIT ?",
        params,
    ).fetchall()
    result = []
    for r in rows:
        options = json.loads(r["options"])
        wrong = conn.execute(
            "SELECT chosen, COUNT(*) AS n FROM attempts WHERE question_id=? AND is_first=1 AND is_correct=0 AND chosen >= 0 "
            "GROUP BY chosen ORDER BY n DESC LIMIT 1",
            (r["id"],),
        ).fetchone()
        result.append({
            "id": r["id"], "text": r["text"], "lesson": r["lesson"], "chapter": r["chapter"],
            "attempts": r["attempts"], "wrong_percent": round(100 * (1 - r["right"] / r["attempts"]), 1),
            "correct_option": options[r["correct"]],
            "common_wrong": {"text": options[wrong["chosen"]], "count": wrong["n"]}
            if wrong and wrong["chosen"] < len(options) else None,
        })
    return result


def teacher_reports(conn) -> list[dict]:
    rows = conn.execute(
        "SELECT r.id, r.note, r.ts, r.sure, r.question_id, u.name AS student, q.text, q.options, q.correct, q.active, "
        "c.name AS chapter FROM reports r JOIN users u ON u.id = r.user_id JOIN questions q ON q.id = r.question_id "
        "JOIN chapters c ON c.id = q.chapter_id WHERE r.status='open' ORDER BY r.sure DESC, r.id DESC LIMIT 200"
    ).fetchall()
    return [dict(r) | {"options": json.loads(r["options"])} for r in rows]


def teacher_feedback(conn) -> dict:
    """Students' open messages, and how they rated the app so far."""
    rows = conn.execute(
        f"SELECT f.id, f.kind, f.rating, f.text, f.ts, u.name AS student, {PHONE_SQL} AS phone, u.role FROM feedback f "
        "JOIN users u ON u.id = f.user_id WHERE f.status='open' ORDER BY f.id DESC LIMIT 200"
    ).fetchall()
    # The last seven days that have ratings: how many students chose each face.
    days: dict[str, dict[int, int]] = {}
    for r in conn.execute("SELECT rating, ts FROM feedback WHERE kind='rating' AND rating IS NOT NULL AND ts > ? ORDER BY ts DESC",
                          (now_ts() - 31 * 86400,)):
        counts = days.setdefault(day_key(today(r["ts"])), {})
        counts[r["rating"]] = counts.get(r["rating"], 0) + 1
    return {
        "rows": [dict(r) | {"phone": "" if r["role"] == "guest" else r["phone"]} for r in rows],
        "today": day_key(today()),
        "days": [{"day": d, "counts": counts} for d, counts in list(days.items())[:7]],
    }


def teacher_goal(conn) -> dict:
    """Who finished today's goal, and who took the daily prize: today or on an earlier day."""
    day = day_key(today())
    rows = conn.execute(
        f"SELECT u.id, u.name, {PHONE_SQL} AS phone, u.role, w.day AS won_day FROM users u "
        "LEFT JOIN prize_winners w ON w.user_id = u.id "
        "WHERE u.role IN ('student', 'guest') AND u.last_goal_day = ? ORDER BY u.name, u.id LIMIT 3000",
        (day,),
    ).fetchall()
    lines = fuel.for_users(conn, [r["id"] for r in rows])
    people = [{
        "id": r["id"], "name": r["name"], "guest": r["role"] == "guest", "fuel": lines.get(r["id"], []),
        "phone": "" if r["role"] == "guest" else r["phone"],
        "won": "" if not r["won_day"] else ("today" if r["won_day"] == day else "before"),
    } for r in rows]
    return {
        "rows": people,
        "winners": [p for p in people if p["won"] == "today"],
        "can_pick": sum(1 for p in people if not p["guest"] and not p["won"]),
    }


def pick_winner(conn) -> dict:
    """Draw one registered student who finished today's goal and never won before."""
    day = day_key(today())
    row = conn.execute(
        f"SELECT id, name, {PHONE_SQL} AS phone FROM users WHERE role = 'student' AND last_goal_day = ? "
        "AND id NOT IN (SELECT user_id FROM prize_winners) ORDER BY RANDOM() LIMIT 1",
        (day,),
    ).fetchone()
    if not row:
        raise GameError("مفيش حد يتسحب عليه: كل اللي خلّصوا هدف النهارده بحساب مسجّل كسبوا قبل كده، أو لسه محدش خلّص.")
    conn.execute("INSERT INTO prize_winners(user_id, day, ts) VALUES (?, ?, ?)", (row["id"], day, int(time.time())))
    return dict(row)


def unpick_winner(conn, user_id: int) -> None:
    """Take back a draw made today by mistake; an earlier day's winner stays."""
    done = conn.execute("DELETE FROM prize_winners WHERE user_id = ? AND day = ?", (user_id, day_key(today())))
    if not done.rowcount:
        raise GameError("الطالب ده ما اتسحبش النهارده، فمفيش اختيار يتلغي.")


def teacher_streaks(conn, minimum: int = 3) -> list[dict]:
    d = today()
    alive = (day_key(d), day_key(d - timedelta(days=1)))
    rows = conn.execute(
        f"SELECT id, name, {PHONE_SQL} AS phone, streak, best_streak, last_goal_day FROM users WHERE role='student' "
        "AND streak >= ? AND last_goal_day IN (?, ?) ORDER BY streak DESC, id LIMIT 200",
        (minimum, *alive),
    ).fetchall()
    lines = fuel.for_users(conn, [r["id"] for r in rows])
    return [dict(r) | {"fuel": lines.get(r["id"], [])} for r in rows]
