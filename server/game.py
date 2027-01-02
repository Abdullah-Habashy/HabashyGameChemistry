"""Answering questions: scoring, mistakes notebook, combo, daily streak and chapter titles.

Scoring rules
- A question adds to the leaderboards once: the first time the student solves it correctly.
- A correct answer given on the same day as a wrong answer to the same question is review only;
  it counts (for the leaderboards and for the notebook) from the next day on.
- A missed question leaves the notebook after correct answers on NOTEBOOK_CLEAR_DAYS different days.
- Accuracy and the combo use first attempts only.
- The boards rank by points: a counted answer is 1 point, or TIMED_POINTS when it was given
  inside the time limit of a question served with a timer.
- Every RANK_STEP points of the all-time total add a symbol beside the name, and some of them a new title.
- Choice DONT_KNOW ("I don't know") is recorded as a wrong answer.
"""
import base64
import json
import os
import random
import sqlite3
from datetime import timedelta

from . import camp, config
from .timeutil import day_key, now_ts, period_keys, today


DONT_KNOW = -1


class GameError(Exception):
    """A problem the student can act on; the message is shown to them as is."""


def public_question(row: sqlite3.Row, chapter_name: str | None = None) -> dict:
    """The question as the student sees it: options shuffled, no answer key."""
    extra = json.loads(row["extra"] or "{}")
    graphs = extra.get("og") or []
    options = [{"k": i, "text": text} for i, text in enumerate(json.loads(row["options"]))]
    for option in options:
        if option["k"] < len(graphs):
            option["graph"] = graphs[option["k"]]
    random.shuffle(options)
    return {
        "graph": extra.get("qg"),
        "id": row["id"],
        "chapter_id": row["chapter_id"],
        "chapter": chapter_name,
        "lesson": row["lesson"],
        "text": row["text"],
        "options": options,
    }


def _sealed_result(row: sqlite3.Row) -> str:
    """The right choice and its reason, scrambled, so the app can show the result the moment a choice is tapped.

    This only keeps the answer out of plain sight; it is not a secret. Grading and scores stay on the server.
    """
    extra = json.loads(row["extra"] or "{}")
    plain = json.dumps({"c": row["correct"], "e": row["explanation"], "q": extra.get("eq", [])}, ensure_ascii=False).encode()
    salt = os.urandom(16)
    return base64.b64encode(salt + bytes(b ^ salt[i % 16] for i, b in enumerate(plain))).decode()


def _chapter_names(conn: sqlite3.Connection) -> dict[int, str]:
    return {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM chapters")}


MAX_TOPICS = 100
SHUT_SAY = "لسه المحطة بتملأ بنزين ⛽"  # the same words as SHUT_SAY in web/app.js


def locked_chapters(conn: sqlite3.Connection) -> set[int]:
    """Chapters the teacher has closed: shown to the student, but none of their questions are served, old mistakes included."""
    return {r["id"] for r in conn.execute("SELECT id FROM chapters WHERE locked = 1")}


def _scope_filter(chapter_id: int | None, topics) -> tuple[str, list]:
    """SQL condition and parameters limiting questions to a chapter and/or chosen topics.

    A topic is a [chapter_id, lesson] pair. With topics chosen they alone decide the scope.
    """
    pairs = []
    for item in (topics or [])[:MAX_TOPICS]:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise GameError("اختيار الموضوعات غير صحيح: كل موضوع لازم يكون [رقم الباب، اسم الموضوع].")
        try:
            pairs.append((int(item[0]), str(item[1])))
        except (TypeError, ValueError):
            raise GameError("اختيار الموضوعات غير صحيح: رقم الباب لازم يكون رقمًا.") from None
    if pairs:
        sql = " AND (" + " OR ".join("(q.chapter_id = ? AND q.lesson = ?)" for _ in pairs) + ")"
        return sql, [value for pair in pairs for value in pair]
    if chapter_id:
        return " AND q.chapter_id = ?", [chapter_id]
    return "", []


def topics(conn, user_id: int) -> list[dict]:
    """Every chapter with its topics: questions in each, how many the student answered (done) and solved."""
    rows = conn.execute(
        "SELECT q.chapter_id, q.lesson, COUNT(*) AS total, "
        "SUM(CASE WHEN uq.solved = 1 THEN 1 ELSE 0 END) AS solved, COUNT(uq.question_id) AS done "
        "FROM questions q LEFT JOIN user_question uq ON uq.question_id = q.id AND uq.user_id = ? "
        "WHERE q.active = 1 AND q.lesson != '' GROUP BY q.chapter_id, q.lesson ORDER BY q.chapter_id, MIN(q.id)",
        (user_id,),
    ).fetchall()
    names = _chapter_names(conn)
    locked = locked_chapters(conn)
    allowed = camp.open_pairs(conn, user_id)
    opening = camp.opening_dates(conn, camp.user_batch(conn, user_id)[0]) if allowed else {}
    out: dict[int, dict] = {}
    for r in rows:
        chapter = out.setdefault(r["chapter_id"], {"id": r["chapter_id"], "name": names.get(r["chapter_id"], ""),
                                                  "locked": r["chapter_id"] in locked, "topics": []})
        pair = (r["chapter_id"], r["lesson"])
        is_open = allowed is None or pair in allowed
        chapter["topics"].append({"lesson": r["lesson"], "total": r["total"], "solved": r["solved"] or 0, "done": r["done"],
                                  "open": is_open,
                                  "opens": "" if is_open or pair not in opening else camp.date_label(opening[pair])})
    for chapter in out.values():
        # The camp closes a chapter until its first topic's day arrives.
        if not any(t["open"] for t in chapter["topics"]):
            chapter["locked"] = True
    return list(out.values())


def _camp_filter(conn, user_id: int, chapter_id: int | None, topics) -> tuple[str, list]:
    """Limit new questions to the topics the student's camp day has opened. Names what is closed and until when."""
    allowed = camp.open_pairs(conn, user_id)
    if allowed is None:
        return "", []
    if not allowed:
        raise GameError(camp.closed_reason(conn, user_id))
    opening = camp.opening_dates(conn, camp.user_batch(conn, user_id)[0])
    for item in (topics or [])[:MAX_TOPICS]:
        pair = (int(item[0]), str(item[1]))
        if pair not in allowed:
            when = f" هتتفتح يوم {camp.date_label(opening[pair])}." if pair in opening else " مش في جدول المعسكر."
            raise GameError(f"«{pair[1]}» لسه مقفولة في جدول دفعتك:{when}")
    if chapter_id and not topics and not any(c == chapter_id for c, _lesson in allowed):
        first = min((d for (c, _l), d in opening.items() if c == chapter_id), default=None)
        name = _chapter_names(conn).get(chapter_id, "")
        when = f"هيتفتح يوم {camp.date_label(first)}." if first else "مش في جدول المعسكر."
        raise GameError(f"«{name}» لسه مقفول في جدول دفعتك: {when}")
    pairs = sorted(allowed)
    sql = " AND (" + " OR ".join("(q.chapter_id = ? AND q.lesson = ?)" for _ in pairs) + ")"
    return sql, [value for pair in pairs for value in pair]


def next_question(conn, user_id: int, chapter_id: int | None, source: str, exclude: list[int],
                  topics: list | None = None) -> dict | None:
    params: list = [user_id]
    chapter_sql, scope_params = _scope_filter(chapter_id, topics)
    exclude = [int(x) for x in exclude][:200]
    exclude_sql = f" AND q.id NOT IN ({','.join('?' * len(exclude))})" if exclude else ""
    if source == "mistakes":
        sql = (
            "SELECT q.* FROM user_question uq JOIN questions q ON q.id = uq.question_id "
            "WHERE uq.user_id = ? AND uq.in_notebook = 1 AND q.active = 1"
            " AND q.chapter_id NOT IN (SELECT id FROM chapters WHERE locked = 1)"
            f"{chapter_sql}{exclude_sql} ORDER BY RANDOM() LIMIT 1"
        )
    else:
        if chapter_id and chapter_id in locked_chapters(conn):
            raise GameError(SHUT_SAY)
        camp_sql, camp_params = _camp_filter(conn, user_id, chapter_id, topics)
        scope_params = scope_params + camp_params
        sql = (
            "SELECT q.* FROM questions q LEFT JOIN user_question uq "
            "ON uq.question_id = q.id AND uq.user_id = ? "
            "WHERE q.active = 1 AND uq.question_id IS NULL "
            "AND q.chapter_id NOT IN (SELECT id FROM chapters WHERE locked = 1)"
            f"{chapter_sql}{camp_sql}{exclude_sql} "
            "ORDER BY RANDOM() LIMIT 1"
        )
    params.extend(scope_params)
    params.extend(exclude)
    row = conn.execute(sql, params).fetchone()
    if row is None:
        return None
    return public_question(row, _chapter_names(conn).get(row["chapter_id"])) | {"sealed": _sealed_result(row)}


def current_streak(user: sqlite3.Row, now: int | None = None) -> int:
    """The streak is alive while the daily goal was met today or yesterday."""
    if not user["last_goal_day"]:
        return 0
    d = today(now)
    if user["last_goal_day"] in (day_key(d), day_key(d - timedelta(days=1))):
        return user["streak"]
    return 0


def _notify(conn, user_id: int, kind: str, text: str, now: int) -> None:
    conn.execute(
        "INSERT INTO notifications(user_id, kind, text, ts) VALUES(?,?,?,?)", (user_id, kind, text, now)
    )


def _AR(n: int) -> str:
    return str(n).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))


def _days_text(streak: int) -> str:
    """The run of days said the way a person would say it, in Arabic digits."""
    n = str(streak).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
    if streak <= 1:
        return "ده أول يوم ليك، كمّل بكره"
    if streak == 2:
        return "بقالك يومين متتاليين"
    return f"بقالك {n} أيام متتالية" if streak <= 10 else f"بقالك {n} يوم متتالي"


def _award_badge(conn, user_id: int, code: str, label: str, now: int, events: list) -> None:
    cur = conn.execute(
        "INSERT OR IGNORE INTO badges(user_id, code, label, ts) VALUES(?,?,?,?)", (user_id, code, label, now)
    )
    if cur.rowcount:
        _notify(conn, user_id, "badge", f"حصلت على وسام: {label}", now)
        events.append({"kind": "badge", "text": f"وسام جديد: {label}", "code": code})


def _bump_counts(conn, user_id: int, now: int, points: float = 1) -> None:
    for ptype, pkey in period_keys(today(now)).items():
        conn.execute(
            "INSERT INTO counts(user_id, ptype, pkey, correct, updated_ts) VALUES(?,?,?,?,?) "
            "ON CONFLICT(user_id, ptype, pkey) DO UPDATE SET correct = correct + excluded.correct, "
            "updated_ts = excluded.updated_ts",
            (user_id, ptype, pkey, points, now),
        )


def total_points(conn, user_id: int) -> float:
    row = conn.execute("SELECT SUM(correct) AS n FROM counts WHERE user_id=? AND ptype='a'", (user_id,)).fetchone()
    return row["n"] or 0


def rank_event(before: float, after: float) -> dict | None:
    """What the student earns when the total passes a multiple of RANK_STEP: a new title, or one more symbol."""
    at = int(after // config.RANK_STEP) * config.RANK_STEP
    if at <= before:
        return None
    for need, title in config.RANKS:
        if before < need <= at:
            return {"kind": "rank", "at": need, "title": title, "sign": "", "text": f"لقب جديد: {title}"}
    since = at - max((need for need, _title in config.RANKS if need <= at), default=0)
    sign, text = next(((s, t) for size, s, t in config.RANK_SIGNS if size == since), config.RANK_SIGNS[-1][1:])
    return {"kind": "rank", "at": at, "title": "", "sign": sign, "text": f"{text} {sign}"}


def _check_title(conn, user: sqlite3.Row, chapter_id: int, now: int, events: list) -> None:
    if user["role"] != "student":
        return
    mine = conn.execute(
        "SELECT correct FROM user_chapter WHERE user_id=? AND chapter_id=?", (user["id"], chapter_id)
    ).fetchone()["correct"]
    if mine < config.TITLE_MIN:
        return
    chapter = conn.execute("SELECT name, title FROM chapters WHERE id=?", (chapter_id,)).fetchone()
    holder = conn.execute("SELECT user_id FROM titles WHERE chapter_id=?", (chapter_id,)).fetchone()
    if holder is not None:
        if holder["user_id"] == user["id"]:
            return
        theirs = conn.execute(
            "SELECT correct FROM user_chapter WHERE user_id=? AND chapter_id=?", (holder["user_id"], chapter_id)
        ).fetchone()
        if theirs is not None and theirs["correct"] >= mine:
            return
        _notify(
            conn, holder["user_id"], "title_lost",
            f"{user['name']} خطف منك لقب «{chapter['title']}» بـ {mine} إجابة صحيحة في {chapter['name']}. "
            "حل أسئلة أكتر في الباب عشان ترجّعه!",
            now,
        )
    conn.execute(
        "INSERT INTO titles(chapter_id, user_id, since_ts) VALUES(?,?,?) "
        "ON CONFLICT(chapter_id) DO UPDATE SET user_id=excluded.user_id, since_ts=excluded.since_ts",
        (chapter_id, user["id"], now),
    )
    _notify(conn, user["id"], "title_won", f"مبروك! بقيت «{chapter['title']}»", now)
    events.append({"kind": "title", "text": f"مبروك! بقيت «{chapter['title']}»", "chapter_id": chapter_id})


def _record_activity(conn, user: sqlite3.Row, now: int, events: list) -> None:
    d = today(now)
    day = day_key(d)
    conn.execute(
        "INSERT INTO day_activity(user_id, day, answers) VALUES(?,?,1) "
        "ON CONFLICT(user_id, day) DO UPDATE SET answers = answers + 1",
        (user["id"], day),
    )
    answers = conn.execute(
        "SELECT answers FROM day_activity WHERE user_id=? AND day=?", (user["id"], day)
    ).fetchone()["answers"]
    if answers != config.DAILY_GOAL:
        return
    continues = user["last_goal_day"] == day_key(d - timedelta(days=1))
    streak = user["streak"] + 1 if continues else 1
    conn.execute(
        "UPDATE users SET streak=?, best_streak=MAX(best_streak, ?), last_goal_day=? WHERE id=?",
        (streak, streak, day, user["id"]),
    )
    events.append({"kind": "goal", "text": f"خلصت أسئلة اليوم! {_days_text(streak)}"})
    if streak in config.STREAK_MILESTONES:
        _award_badge(conn, user["id"], f"streak{streak}", config.STREAK_MILESTONES[streak], now, events)


def _apply_answer(conn, user: sqlite3.Row, question: sqlite3.Row, choice: int, mode: str, now: int,
                  points: float = 1) -> dict:
    """Record one answer. The caller holds the write transaction."""
    day = day_key(today(now))
    uid, qid, chapter_id = user["id"], question["id"], question["chapter_id"]
    is_correct = int(choice == question["correct"])
    events: list[dict] = []
    counted = False
    uq = conn.execute("SELECT * FROM user_question WHERE user_id=? AND question_id=?", (uid, qid)).fetchone()
    is_first = uq is None
    combo = user["combo"]

    conn.execute(
        "INSERT OR IGNORE INTO user_chapter(user_id, chapter_id, updated_ts) VALUES(?,?,?)", (uid, chapter_id, now)
    )
    if is_first:
        conn.execute(
            "INSERT INTO user_question(user_id, question_id, first_is_correct, solved, last_wrong_day, "
            "in_notebook, nb_added_ts) VALUES(?,?,?,?,?,?,?)",
            (uid, qid, is_correct, is_correct, None if is_correct else day, 0 if is_correct else 1,
             None if is_correct else now),
        )
        combo = combo + 1 if is_correct else 0
        conn.execute(
            "UPDATE users SET first_attempts = first_attempts + 1, first_correct = first_correct + ?, combo = ?, "
            "best_combo_ts = CASE WHEN ? > best_combo THEN ? ELSE best_combo_ts END, "
            "best_combo = MAX(best_combo, ?) WHERE id = ?",
            (is_correct, combo, combo, now, combo, uid),
        )
        conn.execute(
            "UPDATE user_chapter SET attempted = attempted + 1 WHERE user_id=? AND chapter_id=?", (uid, chapter_id)
        )
        counted = bool(is_correct)
        if is_correct and combo in config.COMBO_MILESTONES:
            _award_badge(conn, uid, f"combo{combo}", config.COMBO_MILESTONES[combo], now, events)
    elif is_correct:
        if uq["last_wrong_day"] is None or day > uq["last_wrong_day"]:
            if not uq["solved"]:
                conn.execute("UPDATE user_question SET solved=1 WHERE user_id=? AND question_id=?", (uid, qid))
                counted = True
            if uq["in_notebook"] and uq["nb_last_correct_day"] != day:
                days = uq["nb_correct_days"] + 1
                cleared = days >= config.NOTEBOOK_CLEAR_DAYS
                conn.execute(
                    "UPDATE user_question SET nb_correct_days=?, nb_last_correct_day=?, in_notebook=? "
                    "WHERE user_id=? AND question_id=?",
                    (days, day, 0 if cleared else 1, uid, qid),
                )
                if cleared:
                    events.append({"kind": "cleared", "text": "السؤال خرج من أخطائك. أتقنته!"})
                else:
                    left = config.NOTEBOOK_CLEAR_DAYS - days
                    events.append({"kind": "notebook", "text": f"فاضل تحله صح في {left} يوم تاني ويخرج من أخطائك"})
        else:
            events.append({
                "kind": "review",
                "text": "إجابة صحيحة، لكنها مراجعة لأنك غلطت في السؤال ده النهارده. حله صح بكرة عشان يتحسب.",
            })
    elif now - conn.execute(
        "SELECT MIN(ts) AS ts FROM attempts WHERE user_id=? AND question_id=?", (uid, qid)
    ).fetchone()["ts"] < config.NOTEBOOK_QUIET_HOURS * 3600:
        # Solving the same question again soon after the first time changes nothing in the mistakes bank.
        events.append({
            "kind": "quiet",
            "text": f"الغلطة دي مش هتتسجل في أخطائك: إعادة حل السؤال قبل {_AR(config.NOTEBOOK_QUIET_HOURS)} ساعة "
                    "من أول مرة حليته مش بتغيّر بنك الأخطاء.",
        })
    else:
        conn.execute(
            "UPDATE user_question SET last_wrong_day=?, in_notebook=1, nb_correct_days=0, "
            "nb_last_correct_day=NULL, nb_added_ts=COALESCE(nb_added_ts, ?) WHERE user_id=? AND question_id=?",
            (day, now, uid, qid),
        )

    conn.execute(
        "INSERT INTO attempts(user_id, question_id, chosen, is_correct, is_first, mode, ts, day) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (uid, qid, choice, is_correct, int(is_first), mode, now, day),
    )
    if counted:
        _bump_counts(conn, uid, now, points)
        total = total_points(conn, uid)
        earned = rank_event(total - points, total)
        if earned:
            events.append(earned)
        conn.execute(
            "UPDATE user_chapter SET correct = correct + 1, updated_ts = ? WHERE user_id=? AND chapter_id=?",
            (now, uid, chapter_id),
        )
        _check_title(conn, user, chapter_id, now, events)
    _record_activity(conn, user, now, events)
    return {
        "question_id": qid,
        "correct": bool(is_correct),
        "correct_choice": question["correct"],
        "explanation": question["explanation"],
        "equations": json.loads(question["extra"] or "{}").get("eq", []),
        "counted": counted,
        "points": points if counted else 0,
        "first_attempt": is_first,
        "combo": combo,
        "events": events,
    }


def _load_question(conn, question_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM questions WHERE id=? AND active=1", (question_id,)).fetchone()
    if row is None:
        raise GameError(f"السؤال رقم {question_id} غير موجود أو تم إيقافه. اضغط «السؤال التالي».")
    return row


def _check_choice(question: sqlite3.Row, choice) -> int:
    count = len(json.loads(question["options"]))
    if choice == DONT_KNOW and not isinstance(choice, bool):
        return DONT_KNOW
    if not isinstance(choice, int) or isinstance(choice, bool) or not 0 <= choice < count:
        raise GameError(f"الاختيار المرسل للسؤال رقم {question['id']} غير صالح. اختر إجابة من الاختيارات المعروضة.")
    return choice


def serve_timed(conn, user_id: int, question_id: int, now: int | None = None) -> None:
    """Remember when a question was shown with a timer, so only an answer inside the limit earns the bonus."""
    conn.execute(
        "INSERT INTO timed_serve(user_id, question_id, ts) VALUES(?,?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET question_id=excluded.question_id, ts=excluded.ts",
        (user_id, question_id, now or now_ts()),
    )


def answer(conn, user_id: int, question_id: int, choice, now: int | None = None, timed: bool = False,
           tag: str = "") -> dict:
    """`tag` names one tap: when the network drops the reply and the app sends the tap again, it is counted once."""
    now = now or now_ts()
    conn.execute("BEGIN IMMEDIATE")
    try:
        user = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if tag and user["last_answer"] == tag:
            conn.execute("ROLLBACK")
            return {"repeat": True}
        question = _load_question(conn, question_id)
        points = 1
        if timed:
            served = conn.execute(
                "SELECT ts FROM timed_serve WHERE user_id=? AND question_id=?", (user_id, question_id)
            ).fetchone()
            if served and now - served["ts"] <= config.TIMED_SECONDS + config.TIMED_GRACE_SECONDS:
                points = config.TIMED_POINTS
            conn.execute("DELETE FROM timed_serve WHERE user_id=?", (user_id,))
        result = _apply_answer(conn, user, question, _check_choice(question, choice), "practice", now, points)
        conn.execute("UPDATE users SET last_answer=? WHERE id=?", (tag, user_id))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return result


def start_exam(conn, user_id: int, chapter_id: int | None, size: int, now: int | None = None,
               topics: list | None = None) -> dict:
    now = now or now_ts()
    if size not in config.EXAM_SIZES:
        raise GameError(f"عدد أسئلة الامتحان لازم يكون واحدًا من: {', '.join(map(str, config.EXAM_SIZES))}.")
    chapter_sql, scope_params = _scope_filter(chapter_id, topics)
    camp_sql, camp_params = _camp_filter(conn, user_id, chapter_id, topics)
    chapter_sql += camp_sql
    params = [user_id] + scope_params + camp_params + [size]
    # New questions first, then ones already answered, so a small bank still fills an exam.
    rows = conn.execute(
        "SELECT q.* FROM questions q LEFT JOIN user_question uq ON uq.question_id = q.id AND uq.user_id = ? "
        "WHERE q.active = 1 AND q.chapter_id NOT IN (SELECT id FROM chapters WHERE locked = 1)"
        f"{chapter_sql} ORDER BY (uq.question_id IS NOT NULL), RANDOM() LIMIT ?",
        params,
    ).fetchall()
    if not rows:
        raise GameError("مفيش أسئلة متاحة في الباب أو الموضوعات المختارة. غيّر اختيارك أو اختر «كل الأبواب».")
    random.shuffle(rows)
    duration = len(rows) * config.EXAM_SECONDS_PER_QUESTION
    cur = conn.execute(
        "INSERT INTO exams(user_id, question_ids, started_ts, deadline_ts) VALUES(?,?,?,?)",
        (user_id, json.dumps([r["id"] for r in rows]), now, now + duration),
    )
    names = _chapter_names(conn)
    return {
        "exam_id": cur.lastrowid,
        "seconds": duration,
        "questions": [public_question(r, names.get(r["chapter_id"])) for r in rows],
    }


def submit_exam(conn, user_id: int, exam_id: int, answers: dict, now: int | None = None) -> dict:
    now = now or now_ts()
    conn.execute("BEGIN IMMEDIATE")
    try:
        exam = conn.execute("SELECT * FROM exams WHERE id=? AND user_id=?", (exam_id, user_id)).fetchone()
        if exam is None:
            raise GameError(f"الامتحان رقم {exam_id} غير موجود في حسابك. ابدأ امتحانًا جديدًا.")
        if exam["submitted_ts"] is not None:
            raise GameError("الامتحان ده اتسلّم قبل كده، ومينفعش يتسلّم مرتين.")
        late = now - exam["deadline_ts"]
        if late > config.EXAM_GRACE_SECONDS:
            conn.execute("UPDATE exams SET submitted_ts=?, score=0 WHERE id=?", (now, exam_id))
            conn.execute("COMMIT")
            raise GameError(f"وقت الامتحان انتهى من {late} ثانية، فلم تُحتسب إجاباته. ابدأ امتحانًا جديدًا.")
        user = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        names = _chapter_names(conn)
        items, events, score = [], [], 0
        for qid in json.loads(exam["question_ids"]):
            question = conn.execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone()
            extra = json.loads(question["extra"] or "{}")
            item = {
                "id": qid,
                "graph": extra.get("qg"),
                "option_graphs": extra.get("og"),
                "text": question["text"],
                "chapter": names.get(question["chapter_id"]),
                "options": json.loads(question["options"]),
                "chosen": None,
            }
            choice = answers.get(str(qid))
            if choice is None:
                # Unanswered questions stay new: the answer key is not revealed for them.
                item.update(answered=False, correct=False)
            else:
                result = _apply_answer(conn, user, question, _check_choice(question, choice), "exam", now)
                # Later answers in this exam must see the combo and streak this one produced.
                user = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
                score += int(result["correct"])
                events.extend(e for e in result["events"] if e["kind"] in ("badge", "title", "goal", "cleared"))
                item.update(
                    answered=True, chosen=choice, correct=result["correct"],
                    correct_choice=result["correct_choice"], explanation=result["explanation"],
                    equations=result["equations"],
                    counted=result["counted"],
                )
            items.append(item)
        conn.execute("UPDATE exams SET submitted_ts=?, score=? WHERE id=?", (now, score, exam_id))
        conn.execute("COMMIT")
    except GameError:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return {"score": score, "total": len(items), "items": items, "events": events}


def notebook(conn, user_id: int, chapter_id: int | None = None) -> list[dict]:
    chapter_sql = " AND q.chapter_id = ?" if chapter_id else ""
    params = [user_id] + ([chapter_id] if chapter_id else [])
    rows = conn.execute(
        "SELECT q.id, q.text, q.lesson, q.chapter_id, c.name AS chapter, uq.nb_correct_days, uq.last_wrong_day "
        "FROM user_question uq JOIN questions q ON q.id = uq.question_id JOIN chapters c ON c.id = q.chapter_id "
        f"WHERE uq.user_id = ? AND uq.in_notebook = 1 AND q.active = 1 AND c.locked = 0{chapter_sql} "
        "ORDER BY uq.last_wrong_day DESC, q.id LIMIT 1000",
        params,
    ).fetchall()
    return [dict(r) | {"needed": config.NOTEBOOK_CLEAR_DAYS} for r in rows]
