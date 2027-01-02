"""SQLite storage: schema, connections and the question import."""
import json
import sqlite3
from pathlib import Path

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT NOT NULL UNIQUE,
    pw_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'student',
    created_ts INTEGER NOT NULL,
    first_attempts INTEGER NOT NULL DEFAULT 0,
    first_correct INTEGER NOT NULL DEFAULT 0,
    combo INTEGER NOT NULL DEFAULT 0,
    best_combo INTEGER NOT NULL DEFAULT 0,
    best_combo_ts INTEGER NOT NULL DEFAULT 0,
    streak INTEGER NOT NULL DEFAULT 0,
    best_streak INTEGER NOT NULL DEFAULT 0,
    last_goal_day TEXT
);
CREATE TABLE IF NOT EXISTS kept (
    user_id INTEGER NOT NULL REFERENCES users(id),
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY (user_id, key)
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    expires_ts INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS chapters (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    title TEXT NOT NULL,
    sort INTEGER NOT NULL DEFAULT 0,
    locked INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY,
    ext_id TEXT UNIQUE,
    chapter_id INTEGER NOT NULL REFERENCES chapters(id),
    lesson TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL,
    options TEXT NOT NULL,
    correct INTEGER NOT NULL,
    explanation TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    extra TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS ix_questions_chapter ON questions(chapter_id, active);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    question_id INTEGER NOT NULL,
    chosen INTEGER NOT NULL,
    is_correct INTEGER NOT NULL,
    is_first INTEGER NOT NULL,
    mode TEXT NOT NULL,
    ts INTEGER NOT NULL,
    day TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_attempts_question ON attempts(question_id, is_first);
CREATE INDEX IF NOT EXISTS ix_attempts_user ON attempts(user_id, ts);
-- One row per question a student has ever answered.
CREATE TABLE IF NOT EXISTS user_question (
    user_id INTEGER NOT NULL,
    question_id INTEGER NOT NULL,
    first_is_correct INTEGER NOT NULL,
    solved INTEGER NOT NULL DEFAULT 0,
    last_wrong_day TEXT,
    in_notebook INTEGER NOT NULL DEFAULT 0,
    nb_correct_days INTEGER NOT NULL DEFAULT 0,
    nb_last_correct_day TEXT,
    nb_added_ts INTEGER,
    PRIMARY KEY (user_id, question_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_uq_notebook ON user_question(user_id, in_notebook);
-- Leaderboard counters: ptype is d (day), w (week), m (month) or a (all time).
CREATE TABLE IF NOT EXISTS counts (
    user_id INTEGER NOT NULL,
    ptype TEXT NOT NULL,
    pkey TEXT NOT NULL,
    correct INTEGER NOT NULL,
    updated_ts INTEGER NOT NULL,
    PRIMARY KEY (user_id, ptype, pkey)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_counts_board ON counts(ptype, pkey, correct DESC, updated_ts);
CREATE TABLE IF NOT EXISTS user_chapter (
    user_id INTEGER NOT NULL,
    chapter_id INTEGER NOT NULL,
    attempted INTEGER NOT NULL DEFAULT 0,
    correct INTEGER NOT NULL DEFAULT 0,
    updated_ts INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, chapter_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_uc_board ON user_chapter(chapter_id, correct DESC, updated_ts);
CREATE TABLE IF NOT EXISTS titles (
    chapter_id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    since_ts INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS day_activity (
    user_id INTEGER NOT NULL,
    day TEXT NOT NULL,
    answers INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, day)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS badges (
    user_id INTEGER NOT NULL,
    code TEXT NOT NULL,
    label TEXT NOT NULL,
    ts INTEGER NOT NULL,
    PRIMARY KEY (user_id, code)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    ts INTEGER NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_notifications_user ON notifications(user_id, is_read, id);
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    question_id INTEGER NOT NULL,
    note TEXT NOT NULL,
    ts INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    sure INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS timed_serve (
    user_id INTEGER PRIMARY KEY,
    question_id INTEGER NOT NULL,
    ts INTEGER NOT NULL
);
-- One row per day a user opened the app.
CREATE TABLE IF NOT EXISTS visits (
    user_id INTEGER NOT NULL,
    day TEXT NOT NULL,
    PRIMARY KEY (user_id, day)
) WITHOUT ROWID;
-- Students' messages to the teacher. kind: suggest, problem, complaint, or rating: one a day,
-- the answer to "how do you find the app?" (rating NULL means asked and skipped that day).
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    rating INTEGER,
    text TEXT NOT NULL DEFAULT '',
    ts INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'open'
);
CREATE INDEX IF NOT EXISTS ix_feedback_user ON feedback(user_id, kind);
-- Devices that allowed phone notifications, one reminder per student, and the teacher's messages.
CREATE TABLE IF NOT EXISTS push_subs (
    endpoint TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    p256dh TEXT NOT NULL,
    auth TEXT NOT NULL,
    ts INTEGER NOT NULL
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_push_subs_user ON push_subs(user_id);
CREATE TABLE IF NOT EXISTS reminders (
    user_id INTEGER PRIMARY KEY,
    due_ts INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS broadcasts (
    id INTEGER PRIMARY KEY,
    text TEXT NOT NULL,
    ts INTEGER NOT NULL,
    students INTEGER NOT NULL DEFAULT 0,
    devices INTEGER
);
-- Reserve fuel: a student's own lines about why they study (server/fuel.py).
CREATE TABLE IF NOT EXISTS fuel (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    ts INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_fuel_user ON fuel(user_id);
-- The achievement tab: what a student ticked by hand for a day of the plan. kind: watch (the lesson), solve (a revision day),
-- or cheer (the app celebrated the finished questions of that day, so it does not do it twice).
CREATE TABLE IF NOT EXISTS day_marks (
    user_id INTEGER NOT NULL,
    day INTEGER NOT NULL,
    kind TEXT NOT NULL,
    ts INTEGER NOT NULL,
    PRIMARY KEY (user_id, day, kind)
) WITHOUT ROWID;
-- The daily prize for students who finished the day's goal: a student wins it once.
CREATE TABLE IF NOT EXISTS prize_winners (
    user_id INTEGER PRIMARY KEY,
    day TEXT NOT NULL,
    ts INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS exams (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    question_ids TEXT NOT NULL,
    started_ts INTEGER NOT NULL,
    deadline_ts INTEGER NOT NULL,
    submitted_ts INTEGER,
    score INTEGER
);
"""


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = Path(path or config.DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    conn = connect()
    try:
        conn.executescript(SCHEMA)
        if "extra" not in {r["name"] for r in conn.execute("PRAGMA table_info(questions)")}:
            conn.execute("ALTER TABLE questions ADD COLUMN extra TEXT NOT NULL DEFAULT '{}'")
        if "sure" not in {r["name"] for r in conn.execute("PRAGMA table_info(reports)")}:
            conn.execute("ALTER TABLE reports ADD COLUMN sure INTEGER NOT NULL DEFAULT 1")
        if "locked" not in {r["name"] for r in conn.execute("PRAGMA table_info(chapters)")}:
            conn.execute("ALTER TABLE chapters ADD COLUMN locked INTEGER NOT NULL DEFAULT 0")
        if "batch" not in {r["name"] for r in conn.execute("PRAGMA table_info(users)")}:
            conn.execute("ALTER TABLE users ADD COLUMN batch TEXT NOT NULL DEFAULT ''")
        if "dev_today" not in {r["name"] for r in conn.execute("PRAGMA table_info(users)")}:
            conn.execute("ALTER TABLE users ADD COLUMN dev_today TEXT NOT NULL DEFAULT ''")
        user_cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
        if "fuel_asked" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN fuel_asked INTEGER NOT NULL DEFAULT 0")
        if "fuel_turn" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN fuel_turn INTEGER NOT NULL DEFAULT 0")
        if "fuel_day" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN fuel_day TEXT NOT NULL DEFAULT ''")
        if "platform_id" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN platform_id INTEGER")
        if "last_answer" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN last_answer TEXT NOT NULL DEFAULT ''")
        if "contact_phone" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN contact_phone TEXT NOT NULL DEFAULT ''")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_platform ON users(platform_id)")
        if conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0] == 0:
            added = import_questions(conn, config.SEED_PATH)
            print(f"Database was empty: imported {added} sample questions from {config.SEED_PATH.name}")
    finally:
        conn.close()


def import_questions(conn: sqlite3.Connection, path: Path, replace: bool = False) -> int:
    """Insert or update chapters and questions from a JSON file. Returns the questions written.

    With replace=True every question that is not in the file is switched off (not erased, so
    students' history stays intact).

    Raises ValueError naming the file and the faulty entry when the file is not usable.
    """
    path = Path(path)
    if not path.exists():
        raise ValueError(f"Question file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not valid JSON (line {exc.lineno}, column {exc.colno}): {exc.msg}") from exc
    written = 0
    seen: list[str] = []
    conn.execute("BEGIN IMMEDIATE")
    try:
        for ci, chapter in enumerate(data.get("chapters", [])):
            for field in ("id", "name", "title"):
                if field not in chapter:
                    raise ValueError(f"{path}: chapter #{ci + 1} has no '{field}' field")
            conn.execute(
                "INSERT INTO chapters(id, name, title, sort) VALUES(?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET name=excluded.name, title=excluded.title, sort=excluded.sort",
                (chapter["id"], chapter["name"], chapter["title"], chapter.get("sort", chapter["id"])),
            )
            for qi, q in enumerate(chapter.get("questions", [])):
                where = f"{path}: chapter {chapter['id']}, question #{qi + 1}"
                options = q.get("options")
                if not q.get("text") or not isinstance(options, list) or not 2 <= len(options) <= 6:
                    raise ValueError(f"{where} needs 'text' and 2 to 6 'options'")
                correct = q.get("correct")
                if not isinstance(correct, int) or not 0 <= correct < len(options):
                    raise ValueError(f"{where}: 'correct' must be an option index from 0 to {len(options) - 1}")
                ext_id = q.get("id") or f"c{chapter['id']}-q{qi + 1}"
                conn.execute(
                    "INSERT INTO questions(ext_id, chapter_id, lesson, text, options, correct, explanation, extra) "
                    "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(ext_id) DO UPDATE SET chapter_id=excluded.chapter_id, "
                    "lesson=excluded.lesson, text=excluded.text, options=excluded.options, "
                    "correct=excluded.correct, explanation=excluded.explanation, extra=excluded.extra, active=1",
                    (ext_id, chapter["id"], q.get("lesson", ""), q["text"],
                     json.dumps(options, ensure_ascii=False), correct, q.get("explanation", ""),
                     json.dumps(q.get("extra") or {}, ensure_ascii=False)),
                )
                seen.append(ext_id)
                written += 1
        if replace:
            conn.execute("CREATE TEMP TABLE IF NOT EXISTS keep_ids(ext_id TEXT PRIMARY KEY)")
            conn.execute("DELETE FROM keep_ids")
            conn.executemany("INSERT OR IGNORE INTO keep_ids VALUES(?)", [(x,) for x in seen])
            conn.execute("UPDATE questions SET active=0 WHERE ext_id IS NULL OR ext_id NOT IN (SELECT ext_id FROM keep_ids)")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return written
