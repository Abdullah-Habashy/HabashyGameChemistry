"""The 30-day camp: each student belongs to a batch, and a batch opens the day's topics one study day at a time.

Study days are Saturday to Wednesday; Thursday and Friday open nothing new. Topics of earlier
days stay open. Set HG_CAMP=0 to switch the whole schedule off (every topic open again).
"""
import sqlite3
from datetime import date, timedelta

from . import config
from .auth import PHONE_SQL
from .timeutil import now_ts, today


class CampError(Exception):
    """A camp problem that should be shown to the user as-is."""


# Batch id is its first day.
BATCHES = ("2027-01-02", "2027-01-09", "2027-01-16")

_ORDINALS = ("أولًا", "ثانيًا", "ثالثًا", "رابعًا", "خامسًا", "سادسًا", "سابعًا", "ثامنًا", "تاسعًا", "عاشرًا",
             "حادي عشر", "ثاني عشر", "ثالث عشر", "رابع عشر", "خامس عشر", "سادس عشر")
_CHAPTERS = {1: "الأول", 2: "الثاني", 3: "الثالث", 4: "الرابع"}
_WEEKDAYS = ("الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد")
_MONTHS = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر")

# One entry per study day: (chapter, topics of that chapter by their order, task as the printed plan words it).
# A day without topics is a revision day: it opens nothing new.
SCHEDULE = (
    (1, (1, 2), "موقع العناصر الانتقالية والسلاسل"),
    (1, (3, 4), "استخدامات عناصر السلسلة الأولى - التركيب الإلكتروني والمفردة"),
    (1, (5, 6), "حالات التأكسد - استقرار الأيونات"),
    (1, (7, 8, 9), "طاقات التأين - تعريف العنصر الانتقالي - الخواص العامة"),
    (1, (10, 11), "الخواص المغناطيسية - النشاط الحفزي"),
    (1, (12, 13), "خامات الحديد - الاستخلاص وإنتاج الصلب"),
    (1, (14,), "السبائك"),
    (1, (15,), "خواص الحديد وأكاسيده ومركباته"),
    (1, (), "مراجعة الباب الأول"),
    (2, (1, 2, 3), "أنواع التحليل - أساس الكشف وثبات الأحماض - الذوبانية والرواسب"),
    (2, (4,), "أنيونات مجموعة HCl المخفف"),
    (2, (5, 6), "أنيونات مجموعة H₂SO₄ المركز ومجموعة BaCl₂"),
    (2, (7, 8), "الكاتيونات: المجموعات الأولى والثانية والثالثة"),
    (2, (9, 10, 13), "الكالسيوم - التعرف على الأملاح وفصلها - المعايرة والأدلة"),
    (3, (1, 2, 3), "التام والانعكاسي - حالة الاتزان - معدل التفاعل"),
    (3, (4, 5), "العوامل المؤثرة على المعدل - ثابت الاتزان"),
    (3, (7, 8), "قاعدة لوشاتيليه - العامل الحفاز"),
    (3, (9, 10, 11), "المحاليل الإلكتروليتية - ثابت التأين Ka - Kb - الأيون المشترك"),
    (4, (1,), "الأكسدة والاختزال - الخلية الجلفانية (دانيال)"),
    (4, (2,), "جهود الأقطاب - السلسلة الكهروكيميائية - القوة الدافعة"),
    (4, (3,), "البطاريات وخلية الوقود - تآكل الفلزات"),
    (4, (4, 5), "الخلايا الإلكتروليتية - الطلاء والتنقية واستخلاص الألومنيوم"),
    (0, (), "مراجعة الأبواب الثاني والثالث والرابع"),
    (2, (11, 12), "المول والحسابات الكيميائية - التركيز والتخفيف"),
    (2, (14,), "حسابات المعايرة"),
    (2, (15, 16), "التحليل الكتلي: التطاير والترسيب"),
    (3, (6, 12), "مسائل Kc - Kp - قانون استفالد - الحاصل الأيوني Kw"),
    (3, (13, 14), "الأس الهيدروجيني pH - حاصل الإذابة Ksp"),
    (4, (6,), "قوانين فاراداي - الأسئلة المجمعة على الباب الرابع"),
    (0, (), "مراجعة شاملة على الأربعة أبواب وتصحيح الغلط"),
)

# The achievement tab lists the days of these chapters only. Add 2, 3, 4 and 0 (shared revision) to show the rest.
TAB_CHAPTERS = (1,)


def on() -> bool:
    return bool(config.CAMP_ON)


def _today(pretend: str = "") -> date:
    """Today for the schedule. `pretend` is a developer's own trial date (users.dev_today)."""
    if pretend:
        return date.fromisoformat(pretend)
    return date.fromisoformat(config.CAMP_TODAY) if config.CAMP_TODAY else today()


def date_label(d: date) -> str:
    return f"{_WEEKDAYS[d.weekday()]} {d.day} {_MONTHS[d.month - 1]}"


def short_label(d: date) -> str:
    return f"{d.day} {_MONTHS[d.month - 1]}"


def batch_label(batch: str) -> str:
    d = date.fromisoformat(batch)
    return f"دفعة {d.day} {_MONTHS[d.month - 1]}"


def day_dates(batch: str) -> list[date]:
    """The calendar date of each of the 30 study days: Thursdays and Fridays are skipped."""
    d, out = date.fromisoformat(batch), []
    while len(out) < len(SCHEDULE):
        if d.weekday() not in (3, 4):
            out.append(d)
        d += timedelta(days=1)
    return out


def current_day(batch: str, on_date: date | None = None) -> int:
    """How many study days of the batch have started: 0 before the first one, 30 from the last one on."""
    on_date = on_date or _today()
    return sum(1 for d in day_dates(batch) if d <= on_date)


def guest_batches(on_date: date) -> tuple[str, ...]:
    """Batches a guest may join: the newest one already running and those still to come.

    A guest account costs nothing to make, so an older batch (more topics open) is for registered students only.
    """
    started = [b for b in BATCHES if date.fromisoformat(b) <= on_date]
    return tuple(b for b in BATCHES if b >= started[-1]) if started else BATCHES


def batches(role: str = "student", on_date: date | None = None) -> list[dict]:
    allowed = guest_batches(on_date or _today()) if role == "guest" else BATCHES
    out = []
    for batch in BATCHES:
        dates = day_dates(batch)
        out.append({"id": batch, "label": batch_label(batch), "closed": batch not in allowed,
                    "range": f"من {date_label(dates[0])} إلى {date_label(dates[-1])}"})
    return out


def _lesson_names(conn: sqlite3.Connection) -> dict[tuple[int, int], str]:
    """(chapter, order of the topic in it) -> the topic's full name, read from its leading ordinal."""
    names = {}
    for r in conn.execute("SELECT DISTINCT chapter_id, lesson FROM questions WHERE active = 1 AND lesson != ''"):
        head = r["lesson"].split(":")[0].strip()
        if head in _ORDINALS:
            names[(r["chapter_id"], _ORDINALS.index(head) + 1)] = r["lesson"]
    return names


def day_pairs(conn: sqlite3.Connection) -> list[list[tuple[int, str]]]:
    """For each study day, the (chapter_id, lesson) pairs it opens."""
    names = _lesson_names(conn)
    return [[(chapter, names[(chapter, order)]) for order in orders if (chapter, order) in names]
            for chapter, orders, _task in SCHEDULE]


def user_batch(conn: sqlite3.Connection, user_id: int) -> tuple[str, str]:
    row = conn.execute("SELECT batch, role FROM users WHERE id=?", (user_id,)).fetchone()
    return (row["batch"], row["role"]) if row else ("", "")


def _pretend(conn: sqlite3.Connection, user_id: int) -> str:
    row = conn.execute("SELECT dev_today FROM users WHERE id=?", (user_id,)).fetchone()
    return row["dev_today"] if row else ""


def open_pairs(conn: sqlite3.Connection, user_id: int) -> set[tuple[int, str]] | None:
    """Topics the student may get new questions from today. None means the camp does not limit this user."""
    if not on():
        return None
    batch, role = user_batch(conn, user_id)
    if role == "teacher":
        return None
    if batch not in BATCHES:
        return set()
    reached = current_day(batch, _today(_pretend(conn, user_id)))
    return {pair for pairs in day_pairs(conn)[:reached] for pair in pairs}


def opening_dates(conn: sqlite3.Connection, batch: str) -> dict[tuple[int, str], date]:
    dates = day_dates(batch)
    return {pair: dates[i] for i, pairs in enumerate(day_pairs(conn)) for pair in pairs}


def closed_reason(conn: sqlite3.Connection, user_id: int) -> str:
    """Why nothing is open for this student, in words they can act on."""
    batch, _role = user_batch(conn, user_id)
    if batch not in BATCHES:
        return "اختار دفعتك في المعسكر الأول: من غيرها التطبيق مش عارف جدولك في أي يوم."
    return f"{batch_label(batch)} تبدأ يوم {date_label(date.fromisoformat(batch))}. أول جزئية هتتفتح لك يومها."


def choose(conn: sqlite3.Connection, user_id: int, batch: str) -> None:
    """The student's own, one-time choice. Later changes are the teacher's."""
    if batch not in BATCHES:
        raise CampError(f"الدفعة غير معروفة: {batch!r}. الدفعات المتاحة: {', '.join(BATCHES)}.")
    current, role = user_batch(conn, user_id)
    if current:
        raise CampError(f"أنت مسجل في {batch_label(current)}. تغيير الدفعة من المدرس بس: ابعت له من «قول رأيك».")
    if role == "guest" and batch not in guest_batches(_today(_pretend(conn, user_id))):
        raise CampError(f"{batch_label(batch)} بدأت قبل كده، والزائر ما يقدرش يدخلها. اعمل حساب برقم موبايلك وبعدها اخترها.")
    conn.execute("UPDATE users SET batch=? WHERE id=?", (batch, user_id))


def set_by_teacher(conn: sqlite3.Connection, user_id: int, batch: str) -> None:
    """Move a student to a batch, or clear it ('') so the student chooses again."""
    if batch and batch not in BATCHES:
        raise CampError(f"الدفعة غير معروفة: {batch!r}. الدفعات المتاحة: {', '.join(BATCHES)}.")
    done = conn.execute("UPDATE users SET batch=? WHERE id=? AND role != 'teacher'", (batch, user_id))
    if done.rowcount == 0:
        raise CampError(f"مفيش طالب برقم {user_id}.")


def view(conn: sqlite3.Connection, user) -> dict | None:
    """What the solving screens need from the schedule. None means the schedule does not limit this user."""
    return plan(conn, user) if on() and user["role"] != "teacher" else None


def plan(conn: sqlite3.Connection, user) -> dict:
    """The batch, today's day number and the 30 days with their two ticks. Works with the schedule's lock off too."""
    batch = user["batch"] if user["batch"] in BATCHES else ""
    now = _today(user["dev_today"])
    out = {"batch": batch, "batches": batches(user["role"], now), "label": batch_label(batch) if batch else "", "day": 0, "days": []}
    if not batch:
        return out
    progress = {(r["chapter_id"], r["lesson"]): (r["total"], r["done"]) for r in conn.execute(
        "SELECT q.chapter_id, q.lesson, COUNT(*) AS total, COUNT(uq.question_id) AS done "
        "FROM questions q LEFT JOIN user_question uq ON uq.question_id = q.id AND uq.user_id = ? "
        "WHERE q.active = 1 GROUP BY q.chapter_id, q.lesson", (user["id"],))}
    marks = {(r["day"], r["kind"]) for r in conn.execute("SELECT day, kind FROM day_marks WHERE user_id=?", (user["id"],))}
    dates, reached = day_dates(batch), current_day(batch, now)
    out["day"] = reached
    out["starts"] = date_label(dates[0])
    out["today"] = dates[reached - 1] == now if reached else False  # false on a Thursday or Friday
    for i, pairs in enumerate(day_pairs(conn)):
        chapter, _orders, task = SCHEDULE[i]
        total = sum(progress.get(p, (0, 0))[0] for p in pairs)
        done = sum(progress.get(p, (0, 0))[1] for p in pairs)
        finished = bool(pairs) and done >= total
        out["days"].append({
            "n": i + 1, "date": date_label(dates[i]), "chapter": _CHAPTERS.get(chapter, ""), "task": task,
            "review": not pairs, "open": i < reached, "today": dates[i] == now,
            "total": total, "done": done, "finished": finished, "topics": pairs,
            "watched": (i + 1, "watch") in marks, "solved": finished or (not pairs and (i + 1, "solve") in marks),
        })
    return out


def tab(conn: sqlite3.Connection, user) -> dict:
    """The achievement tab: the plan cut down to the chapters it shows."""
    out = plan(conn, user)
    if "days" in out:
        out["days"] = [d for d in out["days"] if SCHEDULE[d["n"] - 1][0] in TAB_CHAPTERS]
        # A day whose questions were all answered since the last look is celebrated once, on whatever device comes first.
        for d in out["days"]:
            d["fresh"] = d["finished"] and conn.execute(
                "INSERT OR IGNORE INTO day_marks(user_id, day, kind, ts) VALUES(?,?,'cheer',?)", (user["id"], d["n"], now_ts())).rowcount > 0
    return out


def mark(conn: sqlite3.Connection, user, day, kind, on_: bool) -> None:
    """Tick or untick a day by hand: the lesson on any day, the solving only on a revision day (the rest is counted)."""
    if not isinstance(day, int) or not 1 <= day <= len(SCHEDULE) or kind not in ("watch", "solve"):
        raise CampError(f"الطلب غير صحيح: يوم {day!r} وعلامة {kind!r}.")
    if user["batch"] not in BATCHES:
        raise CampError("اختار دفعتك الأول، علشان الجدول يعرف تواريخ أيامك.")
    if kind == "solve" and SCHEDULE[day - 1][1]:
        raise CampError("علامة الحل بتيجي لوحدها لما تجاوب كل أسئلة اليوم.")
    if not on_:
        conn.execute("DELETE FROM day_marks WHERE user_id=? AND day=? AND kind=?", (user["id"], day, kind))
        return
    if day > current_day(user["batch"], _today(user["dev_today"])):
        raise CampError(f"اليوم ده لسه ما جاش: ميعاده {date_label(day_dates(user['batch'])[day - 1])}.")
    conn.execute("INSERT OR IGNORE INTO day_marks(user_id, day, kind, ts) VALUES(?,?,?,?)", (user["id"], day, kind, now_ts()))


def teacher_counts(conn: sqlite3.Connection) -> list[dict]:
    rows = {r["batch"]: r["n"] for r in conn.execute(
        "SELECT batch, COUNT(*) AS n FROM users WHERE role != 'teacher' GROUP BY batch")}
    out = [{"id": b, "label": batch_label(b), "students": rows.get(b, 0), "day": current_day(b)} for b in BATCHES]
    out.append({"id": "", "label": "لسه ما اختاروش", "students": sum(n for b, n in rows.items() if b not in BATCHES), "day": 0})
    return out


def find_students(conn: sqlite3.Connection, query: str, limit: int = 20) -> list[dict]:
    like = f"%{query.strip()}%"
    return [dict(r) | {"batch_label": batch_label(r["batch"]) if r["batch"] in BATCHES else "لسه ما اختارش"}
            for r in conn.execute(
                f"SELECT id, name, {PHONE_SQL} AS phone, role, batch FROM users "
                "WHERE role != 'teacher' AND (name LIKE ? OR phone LIKE ? OR contact_phone LIKE ?) "
                "ORDER BY name LIMIT ?", (like, like, like, limit))]


# ---------------------------------------------------------------- the developer's own trial settings

def dev_key() -> str:
    """The secret in the developer link (data/dev_key.txt, made on first use). Whoever has it may try things on their own account."""
    import secrets
    path = config.DATA_DIR / "dev_key.txt"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_urlsafe(18), encoding="ascii")
    return path.read_text(encoding="ascii").strip()


def dev_set(conn: sqlite3.Connection, user_id: int, key: str, pretend: str | None, reset_batch: bool) -> None:
    """Pretend it is another day, or choose the batch again: for the calling account only."""
    import secrets
    if not secrets.compare_digest(str(key), dev_key()):
        raise CampError("مفتاح المطوّر غير صحيح: افتح رابط المطوّر من جديد (الملف data/dev_link.txt).")
    if pretend is not None:
        if pretend:
            try:
                date.fromisoformat(pretend)
            except ValueError:
                raise CampError(f"تاريخ التجربة غير صحيح: {pretend!r}. الصيغة المطلوبة YYYY-MM-DD زي 2027-01-02.") from None
        conn.execute("UPDATE users SET dev_today=? WHERE id=?", (pretend, user_id))
    if reset_batch:
        conn.execute("UPDATE users SET batch='' WHERE id=?", (user_id,))
