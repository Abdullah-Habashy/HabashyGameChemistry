"""End-to-end checks of the scoring rules and the HTTP API on a temporary database."""
import base64
import json
import os
import tempfile
import time
import types
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="hg-test-")
os.environ["HG_DB_PATH"] = str(Path(_TMP) / "test.db")
os.environ["HG_DAILY_GOAL"] = "3"
os.environ["HG_ACCURACY_MIN"] = "4"
os.environ["HG_TITLE_MIN"] = "2"
os.environ["HG_OPEN_SIGNUP"] = "1"  # closed on the live app; test_closed_signup covers that
os.environ["HG_CAMP"] = "0"  # the camp schedule has its own tests, which switch it on

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server import auth, boards, camp, config, db, fuel, game, platform, push  # noqa: E402
from server.main import app  # noqa: E402

DAY = 86400
T0 = 1_800_000_000  # a fixed moment; tests move forward in whole days from here


@pytest.fixture()
def conn():
    if config.DB_PATH.exists():
        for suffix in ("", "-wal", "-shm"):
            Path(str(config.DB_PATH) + suffix).unlink(missing_ok=True)
    db.init_db()
    boards.clear_cache()
    c = db.connect()
    yield c
    c.close()


def make_user(conn, n, role="student"):
    return auth.create_user(conn, f"طالب رقم{n}", f"0100000{n:04d}", "secret1", role=role)


def questions(conn, chapter_id):
    return conn.execute("SELECT * FROM questions WHERE chapter_id=? ORDER BY id", (chapter_id,)).fetchall()


def wrong_choice(q):
    return (q["correct"] + 1) % 4


def count(conn, uid, ptype="a"):
    row = conn.execute("SELECT SUM(correct) AS n FROM counts WHERE user_id=? AND ptype=?", (uid, ptype)).fetchone()
    return row["n"] or 0


def test_seed_is_loaded_and_valid(conn):
    assert conn.execute("SELECT COUNT(*) FROM chapters").fetchone()[0] == 4
    assert conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0] == 1956


def test_question_counts_once(conn):
    uid = make_user(conn, 1)
    q = questions(conn, 1)[0]
    first = game.answer(conn, uid, q["id"], q["correct"], now=T0)
    assert first["correct"] and first["counted"] and first["first_attempt"]
    again = game.answer(conn, uid, q["id"], q["correct"], now=T0 + 60)
    assert again["correct"] and not again["counted"]
    assert count(conn, uid) == 1


def test_mistake_flow_and_notebook_exit(conn):
    uid = make_user(conn, 1)
    q = questions(conn, 1)[0]
    miss = game.answer(conn, uid, q["id"], wrong_choice(q), now=T0)
    assert not miss["correct"] and miss["correct_choice"] == q["correct"]
    assert len(game.notebook(conn, uid, None)) == 1

    same_day = game.answer(conn, uid, q["id"], q["correct"], now=T0 + 600)
    assert same_day["correct"] and not same_day["counted"]
    assert any(e["kind"] == "review" for e in same_day["events"])
    assert count(conn, uid) == 0

    day2 = game.answer(conn, uid, q["id"], q["correct"], now=T0 + DAY)
    assert day2["counted"] and count(conn, uid) == 1
    assert len(game.notebook(conn, uid, None)) == 1  # one correct day so far

    day2_again = game.answer(conn, uid, q["id"], q["correct"], now=T0 + DAY + 60)
    assert not day2_again["counted"]
    assert len(game.notebook(conn, uid, None)) == 1  # the same day does not count twice

    day3 = game.answer(conn, uid, q["id"], q["correct"], now=T0 + 2 * DAY)
    assert any(e["kind"] == "cleared" for e in day3["events"])
    assert game.notebook(conn, uid, None) == []
    assert count(conn, uid) == 1


def test_wrong_again_resets_notebook_progress(conn):
    uid = make_user(conn, 1)
    q = questions(conn, 1)[0]
    game.answer(conn, uid, q["id"], wrong_choice(q), now=T0)
    game.answer(conn, uid, q["id"], q["correct"], now=T0 + DAY)
    game.answer(conn, uid, q["id"], wrong_choice(q), now=T0 + 2 * DAY)
    assert game.notebook(conn, uid, None)[0]["nb_correct_days"] == 0


def test_wrong_repeat_within_two_days_leaves_the_bank_alone(conn):
    uid = make_user(conn, 1)
    q = questions(conn, 1)[0]
    game.answer(conn, uid, q["id"], q["correct"], now=T0)           # first time: right, nothing in the bank
    again = game.answer(conn, uid, q["id"], wrong_choice(q), now=T0 + 3600)
    assert any(e["kind"] == "quiet" for e in again["events"])
    assert game.notebook(conn, uid, None) == []                      # a quick wrong repeat adds nothing
    later = game.answer(conn, uid, q["id"], wrong_choice(q), now=T0 + 2 * DAY)
    assert not any(e["kind"] == "quiet" for e in later["events"])
    assert len(game.notebook(conn, uid, None)) == 1                  # after 48 hours it counts again


def test_combo_uses_first_attempts(conn):
    uid = make_user(conn, 1)
    qs = questions(conn, 1)
    for i in range(5):
        result = game.answer(conn, uid, qs[i]["id"], qs[i]["correct"], now=T0 + i)
    assert result["combo"] == 5
    assert any(e["kind"] == "badge" for e in result["events"])
    game.answer(conn, uid, qs[0]["id"], wrong_choice(qs[0]), now=T0 + 10)  # review answer: combo untouched
    assert conn.execute("SELECT combo FROM users WHERE id=?", (uid,)).fetchone()["combo"] == 5
    broke = game.answer(conn, uid, qs[5]["id"], wrong_choice(qs[5]), now=T0 + 20)
    assert broke["combo"] == 0
    assert conn.execute("SELECT best_combo FROM users WHERE id=?", (uid,)).fetchone()["best_combo"] == 5


def test_daily_streak_and_badge(conn):
    uid = make_user(conn, 1)
    qs = questions(conn, 1) + questions(conn, 2)
    used = 0
    for day in range(3):
        for _ in range(config.DAILY_GOAL):
            result = game.answer(conn, uid, qs[used]["id"], qs[used]["correct"], now=T0 + day * DAY + used)
            used += 1
        user = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        assert game.current_streak(user, T0 + day * DAY + 100) == day + 1
    assert any(e["kind"] == "badge" for e in result["events"])  # 3-day milestone
    assert game.current_streak(user, T0 + 3 * DAY) == 3  # still alive the next day
    assert game.current_streak(user, T0 + 4 * DAY) == 0  # a missed day breaks it
    game.answer(conn, uid, qs[used]["id"], qs[used]["correct"], now=T0 + 5 * DAY)
    game.answer(conn, uid, qs[used + 1]["id"], qs[used + 1]["correct"], now=T0 + 5 * DAY + 1)
    game.answer(conn, uid, qs[used + 2]["id"], qs[used + 2]["correct"], now=T0 + 5 * DAY + 2)
    user = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    assert user["streak"] == 1 and user["best_streak"] == 3


def test_title_is_taken_and_old_holder_notified(conn):
    a, b = make_user(conn, 1), make_user(conn, 2)
    qs = questions(conn, 4)
    game.answer(conn, a, qs[0]["id"], qs[0]["correct"], now=T0)
    assert conn.execute("SELECT * FROM titles").fetchone() is None  # below TITLE_MIN
    won = game.answer(conn, a, qs[1]["id"], qs[1]["correct"], now=T0 + 1)
    assert any(e["kind"] == "title" for e in won["events"])
    for i in range(2):
        game.answer(conn, b, qs[i]["id"], qs[i]["correct"], now=T0 + 10 + i)
    assert conn.execute("SELECT user_id FROM titles WHERE chapter_id=4").fetchone()["user_id"] == a  # a tie keeps it
    game.answer(conn, b, qs[2]["id"], qs[2]["correct"], now=T0 + 20)
    assert conn.execute("SELECT user_id FROM titles WHERE chapter_id=4").fetchone()["user_id"] == b
    lost = conn.execute("SELECT text FROM notifications WHERE user_id=? AND kind='title_lost'", (a,)).fetchone()
    assert lost is not None and "ملك الكيمياء الكهربية" in lost["text"]
    row = next(t for t in boards.titles_board(conn, a) if t["chapter_id"] == 4)
    assert row["holder"]["user_id"] == b and row["need"] == 2


def test_boards_rank_and_tiebreak(conn, monkeypatch):
    a, b, c = make_user(conn, 1), make_user(conn, 2), make_user(conn, 3)
    qs = questions(conn, 3)
    monkeypatch.setattr("server.timeutil.time.time", lambda: float(T0 + 500))  # freeze "today" for board keys
    for i in range(3):
        game.answer(conn, a, qs[i]["id"], qs[i]["correct"], now=T0 + i)
    for i in range(2):
        game.answer(conn, b, qs[i]["id"], qs[i]["correct"], now=T0 + 100 + i)
    for i in range(2):
        game.answer(conn, c, qs[i]["id"], qs[i]["correct"], now=T0 + 200 + i)
    board = boards.period_board(conn, "d", c)
    assert [r["user_id"] for r in board["rows"]] == [a, b, c]  # b reached 2 before c
    assert board["me"]["rank"] == 3 and board["me"]["above"]["need"] == 1
    assert boards.period_board(conn, "d", a)["me"] == {"rank": 1, "correct": 3}
    assert boards.period_board(conn, "w", b)["me"]["above"]["need"] == 2


def test_exam_scoring_and_unanswered(conn):
    uid = make_user(conn, 1)
    exam = game.start_exam(conn, uid, 4, 10, now=T0)
    assert len(exam["questions"]) == 10 and exam["seconds"] == 600
    assert "correct" not in exam["questions"][0]
    key = {q["id"]: q["correct"] for q in questions(conn, 4)}
    ids = [q["id"] for q in exam["questions"]]
    answers = {str(ids[0]): key[ids[0]], str(ids[1]): (key[ids[1]] + 1) % 4}
    result = game.submit_exam(conn, uid, exam["exam_id"], answers, now=T0 + 100)
    assert result["score"] == 1 and result["total"] == 10
    blank = next(i for i in result["items"] if i["id"] == ids[2])
    assert blank["answered"] is False and "correct_choice" not in blank
    assert count(conn, uid) == 1
    with pytest.raises(game.GameError):
        game.submit_exam(conn, uid, exam["exam_id"], answers, now=T0 + 120)
    late = game.start_exam(conn, uid, 4, 10, now=T0)
    with pytest.raises(game.GameError, match="انتهى"):
        game.submit_exam(conn, uid, late["exam_id"], {}, now=T0 + 600 + config.EXAM_GRACE_SECONDS + 5)


def test_next_question_skips_answered(conn):
    uid = make_user(conn, 1)
    qs = questions(conn, 2)
    for q in qs[:-1]:
        game.answer(conn, uid, q["id"], q["correct"], now=T0)
    nxt = game.next_question(conn, uid, 2, "new", [])
    assert nxt["id"] == qs[-1]["id"] and sorted(o["k"] for o in nxt["options"]) == [0, 1, 2, 3]
    game.answer(conn, uid, qs[-1]["id"], wrong_choice(qs[-1]), now=T0)
    assert game.next_question(conn, uid, 2, "new", []) is None
    assert game.next_question(conn, uid, 2, "mistakes", [])["id"] == qs[-1]["id"]
    assert game.next_question(conn, uid, 2, "mistakes", [qs[-1]["id"]]) is None


def test_closed_signup(conn, monkeypatch):
    with TestClient(app) as client:
        assert client.get("/api/entry").json() == {"signup": True}
        details = {"name": "علي حسن", "phone": "01012345678", "password": "secret1"}
        assert client.post("/api/register", json=details).status_code == 200
        client.post("/api/logout", json={})
        monkeypatch.setattr(config, "OPEN_SIGNUP", False)
        assert client.get("/api/entry").json() == {"signup": False}
        for path in ("/api/guest", "/api/register"):
            shut = client.post(path, json=details | {"phone": "01012345679"})
            assert shut.status_code == 403 and "المنصة" in shut.json()["detail"] and not shut.cookies
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
        assert client.post("/api/login", json=details).status_code == 200  # older accounts still sign in


def test_http_api_roundtrip(conn):
    make_user(conn, 99, role="teacher")
    with TestClient(app) as client:
        assert client.get("/api/me").status_code == 401
        bad = client.post("/api/register", json={"name": "علي", "phone": "123", "password": "x"})
        assert bad.status_code == 400 and "اسمك" in bad.json()["detail"]
        assert client.post("/api/register", json={"name": "علي حسن", "phone": "01012345678", "password": "secret1"}).status_code == 200
        dup = client.post("/api/register", json={"name": "علي حسن", "phone": "01012345678", "password": "secret1"})
        assert dup.status_code == 400 and "مسجّل" in dup.json()["detail"]

        q = client.post("/api/question/next", json={"chapter_id": 1, "source": "new"}).json()["question"]
        assert client.post("/api/question/shown", json={"question_id": q["id"]}).json() == {"ok": True}
        assert client.post("/api/question/shown", json={"question_id": "x"}).status_code == 400
        assert "correct" not in q
        real = conn.execute("SELECT correct FROM questions WHERE id=?", (q["id"],)).fetchone()["correct"]
        res = client.post("/api/answer", json={"question_id": q["id"], "choice": real}).json()
        assert res["correct"] and res["counted"] and res["today_answers"] == 1
        assert client.post("/api/answer", json={"question_id": q["id"], "choice": 9}).status_code == 400

        me = client.get("/api/me").json()
        assert me["solved"] == 1 and me["rank_today"]["rank"] == 1 and len(me["chapters"]) == 4
        for path in ("period/d", "period/w", "period/m", "period/a", "accuracy", "combo", "titles", "hall"):
            assert client.get(f"/api/board/{path}").status_code == 200, path
        assert client.get("/api/board/period/d").json()["rows"][0]["name"] == "علي حسن"
        assert client.get("/api/board/hall").json()["current"]["day"]["name"] == "علي حسن"
        assert client.post("/api/report", json={"question_id": q["id"], "note": "الإجابة غلط"}).status_code == 200
        assert client.get("/api/teacher/overview").status_code == 403
        assert client.get("/api/mistakes").json() == []
        assert client.get("/").status_code == 200

        client.post("/api/logout", json={})
        assert client.post("/api/login", json={"phone": "01012345678", "password": "wrong"}).status_code == 400
        assert client.post("/api/login", json={"phone": "01000000099", "password": "secret1"}).status_code == 200
        overview = client.get("/api/teacher/overview").json()
        assert overview["students"] == 1 and overview["open_reports"] == 1
        reports = client.get("/api/teacher/reports").json()
        assert reports[0]["note"] == "الإجابة غلط"
        assert client.post(f"/api/teacher/reports/{reports[0]['id']}", json={"disable_question": True}).status_code == 200
        assert conn.execute("SELECT active FROM questions WHERE id=?", (q["id"],)).fetchone()["active"] == 0
        assert client.get("/api/teacher/hardest").status_code == 200
        assert client.get("/api/teacher/streaks").status_code == 200
        assert client.post("/api/teacher/chapters/3", json={"locked": True}).json() == {"ok": True, "locked": True}
        assert [c["locked"] for c in client.get("/api/teacher/overview").json()["chapters"]] == [False, False, True, False]
        assert client.post("/api/teacher/chapters/3", json={"locked": False}).status_code == 200
        assert client.post("/api/teacher/chapters/77", json={"locked": True}).status_code == 404
        assert client.post("/api/question/shown", json={"question_id": q["id"]}).status_code == 403
        assert client.post("/api/answer", json={"question_id": q["id"], "choice": 0}).status_code == 403


def test_guest_solves_off_the_boards_then_keeps_progress_on_signup(conn):
    with TestClient(app) as client:
        assert client.post("/api/guest", json={}).status_code == 200
        me = client.get("/api/me").json()
        assert me["role"] == "guest" and me["name"] == "زائر"
        q = client.post("/api/question/next", json={"chapter_id": 1, "source": "new"}).json()["question"]
        real = conn.execute("SELECT correct FROM questions WHERE id=?", (q["id"],)).fetchone()["correct"]
        assert client.post("/api/answer", json={"question_id": q["id"], "choice": real}).json()["correct"]
        assert client.get("/api/board/period/d").json()["rows"] == []
        ok = client.post("/api/register", json={"name": "منى علي", "phone": "01055555555", "password": "secret1"})
        assert ok.status_code == 200
        me = client.get("/api/me").json()
        assert me["role"] == "student" and me["name"] == "منى علي" and me["solved"] == 1
        boards.clear_cache()  # the empty board above is kept for 20 seconds
        assert client.get("/api/board/period/d").json()["rows"][0]["name"] == "منى علي"
        assert conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 1


def test_feedback_messages_and_the_daily_experience_question(conn):
    make_user(conn, 99, role="teacher")
    with TestClient(app) as client:
        client.post("/api/guest", json={})
        assert client.get("/api/me").json()["ask_experience"] is False  # first day only
        uid = client.get("/api/me").json()["id"]
        conn.execute("INSERT INTO visits(user_id, day) VALUES(?,?)", (uid, "2026-01-01"))
        assert client.get("/api/me").json()["ask_experience"] is True
        assert client.post("/api/feedback", json={"kind": "rating", "rating": 9}).status_code == 400
        assert client.post("/api/feedback", json={"kind": "rating", "rating": 4, "text": "حلو بس عايز أسئلة أكتر"}).status_code == 200
        assert client.get("/api/me").json()["ask_experience"] is False
        # A second answer the same day is not stored; the next day the screen comes back and a skip counts for that day.
        assert client.post("/api/feedback", json={"kind": "rating", "rating": 3}).status_code == 200
        assert conn.execute("SELECT COUNT(*) FROM feedback").fetchone()[0] == 1
        conn.execute("UPDATE feedback SET ts = ts - 86400")
        assert client.get("/api/me").json()["ask_experience"] is True
        assert client.post("/api/feedback", json={"kind": "rating", "rating": None}).status_code == 200
        assert client.get("/api/me").json()["ask_experience"] is False
        short = client.post("/api/feedback", json={"kind": "problem", "text": "x"})
        assert short.status_code == 400 and "5 حروف" in short.json()["detail"]
        assert client.post("/api/feedback", json={"kind": "other", "text": "رسالة طويلة"}).status_code == 400
        for _ in range(config.FEEDBACK_PER_DAY):
            assert client.post("/api/feedback", json={"kind": "problem", "text": "الصوت مش شغال"}).status_code == 200
        assert "الحد الأقصى" in client.post("/api/feedback", json={"kind": "suggest", "text": "اقتراح جديد"}).json()["detail"]
        assert client.get("/api/teacher/feedback").status_code == 403

        client.post("/api/logout", json={})
        client.post("/api/login", json={"phone": "01000000099", "password": "secret1"})
        box = client.get("/api/teacher/feedback").json()
        assert [d["counts"] for d in box["days"]] == [{"4": 1}] and len(box["rows"]) == config.FEEDBACK_PER_DAY + 1
        assert box["rows"][0]["student"] == "زائر" and box["rows"][0]["phone"] == ""
        assert client.get("/api/teacher/overview").json()["open_feedback"] == len(box["rows"])
        assert client.post(f"/api/teacher/feedback/{box['rows'][0]['id']}", json={}).status_code == 200
        assert client.post("/api/teacher/feedback/99999", json={}).status_code == 404
        assert len(client.get("/api/teacher/feedback").json()["rows"]) == config.FEEDBACK_PER_DAY


def test_graphs_equations_and_replace_import(conn, tmp_path):
    uid = make_user(conn, 1)
    row = conn.execute("SELECT * FROM questions WHERE ext_id='idea-1837'").fetchone()  # one drawing per option
    shown = game.public_question(row)
    assert all("graph" in o for o in shown["options"]) and shown["graph"] is None
    assert game.public_question(conn.execute("SELECT * FROM questions WHERE ext_id='idea-201'").fetchone())["graph"]["bars"]
    eq = conn.execute("SELECT * FROM questions WHERE ext_id='idea-1232'").fetchone()
    assert game.answer(conn, uid, eq["id"], eq["correct"], now=T0)["equations"]
    assert conn.execute("SELECT 1 FROM questions WHERE ext_id='idea-1002'").fetchone() is None  # deleted on the board
    small = tmp_path / "small.json"
    small.write_text(json.dumps({"chapters": [{"id": 1, "name": "x", "title": "y", "questions": [
        {"id": "idea-1", "text": "q", "options": ["a", "b"], "correct": 0}]}]}), encoding="utf-8")
    db.import_questions(conn, small, replace=True)
    assert conn.execute("SELECT COUNT(*) FROM questions WHERE active=1").fetchone()[0] == 1
    assert len(boards.profile(conn, conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())["chapters"]) == 1


def test_topics_limit_practice_and_exam(conn):
    uid = make_user(conn, 1)
    chapters = game.topics(conn, uid)
    assert [len(c["topics"]) for c in chapters] == [15, 16, 14, 6]
    assert sum(t["total"] for c in chapters for t in c["topics"]) == 1956
    first, other = chapters[0]["topics"][1], chapters[3]["topics"][0]
    picked = [[1, first["lesson"]], [4, other["lesson"]]]
    allowed = {first["lesson"], other["lesson"]}
    seen = []
    for _ in range(first["total"] + other["total"]):
        q = game.next_question(conn, uid, None, "new", seen, picked)
        assert q["lesson"] in allowed
        seen.append(q["id"])
    assert game.next_question(conn, uid, None, "new", seen, picked) is None  # the choice is used up
    exam = game.start_exam(conn, uid, None, 20, now=T0, topics=picked)
    assert len(exam["questions"]) == 20 and {q["lesson"] for q in exam["questions"]} <= allowed
    row = conn.execute("SELECT * FROM questions WHERE id=?", (seen[0],)).fetchone()
    game.answer(conn, uid, row["id"], row["correct"], now=T0)
    assert sum(t["solved"] for c in game.topics(conn, uid) for t in c["topics"]) == 1
    with pytest.raises(game.GameError):
        game.next_question(conn, uid, None, "new", [], ["not-a-pair"])


def test_timed_answer_is_worth_more_and_dont_know_is_a_mistake(conn):
    uid = make_user(conn, 77)
    qs = questions(conn, 1)
    game.serve_timed(conn, uid, qs[0]["id"], now=T0)
    fast = game.answer(conn, uid, qs[0]["id"], qs[0]["correct"], now=T0 + 20, timed=True)
    assert fast["counted"] and fast["points"] == config.TIMED_POINTS
    game.serve_timed(conn, uid, qs[1]["id"], now=T0 + 100)
    late = game.answer(conn, uid, qs[1]["id"], qs[1]["correct"],
                       now=T0 + 100 + config.TIMED_SECONDS + config.TIMED_GRACE_SECONDS + 1, timed=True)
    assert late["counted"] and late["points"] == 1  # outside the limit: an ordinary point
    unserved = game.answer(conn, uid, qs[2]["id"], qs[2]["correct"], now=T0 + 300, timed=True)
    assert unserved["points"] == 1  # the bonus needs a question that was served with a timer
    total = conn.execute("SELECT correct FROM counts WHERE user_id=? AND ptype='a'", (uid,)).fetchone()["correct"]
    assert total == config.TIMED_POINTS + 2
    unsure = game.answer(conn, uid, qs[3]["id"], game.DONT_KNOW, now=T0 + 400)
    assert not unsure["correct"] and not unsure["counted"] and unsure["correct_choice"] == qs[3]["correct"]
    assert [m["id"] for m in game.notebook(conn, uid)] == [qs[3]["id"]]


def test_phone_notifications_reminder_and_teacher_message(conn, monkeypatch):
    sent = []
    monkeypatch.setattr(push, "_deliver", lambda sub, payload: sent.append((sub["user_id"], json.loads(payload))) or "ok")
    # The teacher's message is normally sent in the background; here it is sent at once.
    monkeypatch.setattr(push, "send_later", lambda ids, title, body, broadcast_id=None: conn.execute(
        "UPDATE broadcasts SET devices=? WHERE id=?", (push.send_now(conn, ids, title, body), broadcast_id)))
    make_user(conn, 99, role="teacher")
    device = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc", "keys": {"p256dh": "k", "auth": "a"}}
    with TestClient(app) as client:
        client.post("/api/guest", json={})
        uid = client.get("/api/me").json()["id"]
        bad = client.post("/api/push/subscribe", json=device | {"endpoint": "https://evil.example/x"})
        assert bad.status_code == 400 and "evil.example" in bad.json()["detail"]
        assert client.post("/api/push/subscribe", json=device).status_code == 200
        assert client.post("/api/push/subscribe", json=device).status_code == 200  # same device twice: one row
        assert conn.execute("SELECT COUNT(*) FROM push_subs").fetchone()[0] == 1

        assert client.post("/api/reminder", json={"minutes": 5000}).status_code == 400
        assert client.post("/api/reminder", json={"minutes": "soon"}).status_code == 400
        set_ = client.post("/api/reminder", json={"minutes": 15}).json()
        assert set_["devices"] == 1 and client.get("/api/me").json()["reminder_at"] == set_["reminder_at"]
        assert push.run_due(conn, set_["reminder_at"] - 1) == 0 and not sent
        assert push.run_due(conn, set_["reminder_at"]) == 1
        assert sent == [(uid, {"title": push.APP_NAME, "body": push.REMINDER_TEXT})]
        assert push.run_due(conn, set_["reminder_at"] + 60) == 0  # fired once only
        me = client.get("/api/me").json()
        assert me["reminder_at"] is None and me["unread"] == 1
        client.post("/api/reminder", json={"minutes": 15})
        assert client.post("/api/reminder", json={"minutes": 0}).json()["reminder_at"] is None  # cancelled

        assert client.post("/api/teacher/broadcast", json={"text": "مراجعة الباب التالت بكره"}).status_code == 403
        client.post("/api/logout", json={})
        client.post("/api/login", json={"phone": "01000000099", "password": "secret1"})
        assert client.post("/api/teacher/broadcast", json={"text": "هاي"}).status_code == 400
        out = client.post("/api/teacher/broadcast", json={"text": "مراجعة الباب التالت بكره"}).json()
        assert out["students"] == 1 and sent[-1] == (uid, {"title": "رسالة من المدرس", "body": "مراجعة الباب التالت بكره"})
        view = client.get("/api/teacher/broadcasts").json()
        assert view["students"] == 1 and view["devices"] == 1 and view["rows"][0]["devices"] == 1
        assert conn.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND kind='teacher'", (uid,)).fetchone()[0] == 1

    # A device that dropped its subscription is forgotten.
    monkeypatch.setattr(push, "_deliver", lambda sub, payload: "gone")
    assert push.send_now(conn, None, "x", "y") == 0
    assert conn.execute("SELECT COUNT(*) FROM push_subs").fetchone()[0] == 0


def test_closed_chapter_serves_no_new_questions(conn):
    uid = make_user(conn, 1)
    conn.execute("UPDATE chapters SET locked=1 WHERE id IN (2, 3, 4)")
    assert [c["locked"] for c in game.topics(conn, uid)] == [False, True, True, True]
    profile = boards.profile(conn, conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())
    assert [c["locked"] for c in profile["chapters"]] == [False, True, True, True] and profile["chapters"][1]["total"] == 638
    with pytest.raises(game.GameError):
        game.next_question(conn, uid, 2, "new", [])
    # With no chapter named, only open chapters are served.
    assert {game.next_question(conn, uid, None, "new", [])["chapter_id"] for _ in range(30)} == {1}
    conn.execute("UPDATE chapters SET locked=0 WHERE id=2")
    assert game.next_question(conn, uid, 2, "new", [])["chapter_id"] == 2
    # Old mistakes of a closed chapter wait too: kept, but neither listed, counted nor served until it opens.
    q = questions(conn, 2)[0]
    game.answer(conn, uid, q["id"], wrong_choice(q))
    seen = lambda: (len(game.notebook(conn, uid)), game.next_question(conn, uid, None, "mistakes", []) is not None,  # noqa: E731
                    boards.profile(conn, conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())["mistakes"])
    assert seen() == (1, True, 1)
    conn.execute("UPDATE chapters SET locked=1 WHERE id=2")
    assert seen() == (0, False, 0)
    assert all(x["chapter_id"] == 1 for x in game.start_exam(conn, uid, None, 30)["questions"])



# ---------------------------------------------------------------- the 30-day camp

def test_daily_prize_draw_picks_each_registered_finisher_once(conn):
    make_user(conn, 99, role="teacher")
    done = [make_user(conn, n) for n in (1, 2)]
    idle = make_user(conn, 3)
    guest = make_user(conn, 4, role="guest")
    day = boards.day_key(boards.today())
    for uid in done + [guest]:
        conn.execute("UPDATE users SET last_goal_day=? WHERE id=?", (day, uid))
    with TestClient(app) as client:
        assert client.post("/api/guest", json={}).status_code == 200
        assert client.get("/api/teacher/goal").status_code == 403  # a student's eyes never see the list
        client.cookies.clear()
        assert client.post("/api/login", json={"phone": "01000000099", "password": "secret1"}).status_code == 200
        view = client.get("/api/teacher/goal").json()
        assert {p["id"] for p in view["rows"]} == set(done + [guest]) and idle not in {p["id"] for p in view["rows"]}
        assert view["can_pick"] == 2 and view["winners"] == []
        assert next(p for p in view["rows"] if p["id"] == guest)["phone"] == ""
        first = client.post("/api/teacher/goal/pick", json={}).json()
        second = client.post("/api/teacher/goal/pick", json={}).json()
        assert {first["id"], second["id"]} == set(done)  # never the guest, never the same student twice
        empty = client.post("/api/teacher/goal/pick", json={})
        assert empty.status_code == 400 and "كسبوا قبل كده" in empty.json()["detail"]
        assert client.post("/api/teacher/goal/unpick", json={"user_id": first["id"]}).json() == {"ok": True}
        assert client.post("/api/teacher/goal/unpick", json={"user_id": first["id"]}).status_code == 400
        view = client.get("/api/teacher/goal").json()
        assert view["can_pick"] == 1 and [w["id"] for w in view["winners"]] == [second["id"]]
    # A win on an earlier day keeps the student out of later draws.
    conn.execute("UPDATE prize_winners SET day='2000-01-01'")
    conn.execute("DELETE FROM prize_winners WHERE user_id=?", (first["id"],))
    conn.execute("INSERT INTO prize_winners(user_id, day, ts) VALUES (?, '2000-01-01', 0)", (first["id"],))
    assert boards.teacher_goal(conn)["can_pick"] == 0
    with pytest.raises(game.GameError):
        boards.pick_winner(conn)


def test_reserve_fuel_lines_take_turns_and_stay_private(conn):
    make_user(conn, 99, role="teacher")
    mine = ["علشان أشوف فرحة أهلي", "وقل رب زدني علما"]
    with TestClient(app) as client:
        assert client.post("/api/register", json={"name": "علي حسن", "phone": "01012345678", "password": "secret1"}).status_code == 200
        f = client.get("/api/me").json()["fuel"]
        assert f["asked"] is False and f["phrases"] == [] and f["presets"] == list(config.FUEL_PRESETS)
        assert (f["max"], f["chars"]) == (3, 80)
        long = client.post("/api/fuel", json={"phrases": ["س" * (config.FUEL_CHARS + 1)]})
        assert long.status_code == 400 and "81 حرف" in long.json()["detail"]
        many = client.post("/api/fuel", json={"phrases": ["واحد", "اتنين", "تلاتة", "أربعة"]})
        assert many.status_code == 400 and "3 جمل" in many.json()["detail"]
        assert client.get("/api/me").json()["fuel"]["asked"] is False  # a refused save changes nothing
        # Spaces are tidied, a repeat and an empty line are dropped; a line of exactly 80 characters is fine.
        saved = client.post("/api/fuel", json={"phrases": ["  علشان أشوف   فرحة أهلي ", "وقل رب زدني علما", "وقل رب زدني علما", ""]}).json()
        assert saved["phrases"] == mine
        assert client.post("/api/fuel", json={"phrases": mine + ["س" * config.FUEL_CHARS]}).status_code == 200
        assert client.post("/api/fuel", json={"phrases": mine}).json()["phrases"] == mine
        f = client.get("/api/me").json()["fuel"]
        assert f["asked"] and f["phrases"] == mine and f["first_today"] is False  # just written: no card right after

        def show(moment):
            return client.post("/api/fuel/show", json={"moment": moment}).json()["text"]
        assert show("day") == ""
        assert [show("wrong"), show("pause"), show("wrong")] == [mine[0], mine[1], mine[0]]  # one line at a time, in turn
        assert client.post("/api/fuel/show", json={"moment": "later"}).status_code == 400
        conn.execute("UPDATE users SET fuel_day='2000-01-01' WHERE phone='01012345678'")
        assert client.get("/api/me").json()["fuel"]["first_today"] is True
        assert show("day") == mine[1] and show("day") == ""  # once a day

        # On the boards the student's name shows, the lines never do.
        q = client.post("/api/question/next", json={"chapter_id": 1, "source": "new"}).json()["question"]
        real = conn.execute("SELECT correct FROM questions WHERE id=?", (q["id"],)).fetchone()["correct"]
        client.post("/api/answer", json={"question_id": q["id"], "choice": real})
        boards.clear_cache()
        for path in ("period/d", "period/a", "accuracy", "combo", "titles", "hall"):
            body = json.dumps(client.get(f"/api/board/{path}").json(), ensure_ascii=False)
            assert "فرحة أهلي" not in body and "وقل رب زدني علما" not in body, path
        assert "علي حسن" in json.dumps(client.get("/api/board/period/d").json(), ensure_ascii=False)

        # Another student gets none of it, and cannot open the teacher's lists.
        client.cookies.clear()
        assert client.post("/api/register", json={"name": "منى سعيد", "phone": "01012345679", "password": "secret1"}).status_code == 200
        other = client.get("/api/me").json()
        assert other["fuel"]["phrases"] == [] and "فرحة أهلي" not in json.dumps(other, ensure_ascii=False)
        assert show("wrong") == ""
        assert client.get("/api/teacher/students?q=علي").status_code == 403
        assert client.post("/api/fuel/skip", json={}).json() == {"ok": True}  # "later": not asked again, nothing kept
        skipped = client.get("/api/me").json()["fuel"]
        assert skipped["asked"] and skipped["phrases"] == []

        # The teacher reads the lines beside the student's name, and has none of their own.
        client.cookies.clear()
        assert client.post("/api/login", json={"phone": "01000000099", "password": "secret1"}).status_code == 200
        assert client.get("/api/me").json()["fuel"] is None
        assert client.post("/api/fuel", json={"phrases": ["x"]}).status_code == 403
        found = client.get("/api/teacher/students?q=علي").json()
        assert [s["fuel"] for s in found if s["name"] == "علي حسن"] == [mine]
        day = boards.day_key(boards.today())
        conn.execute("UPDATE users SET last_goal_day=?, streak=5, best_streak=5 WHERE phone='01012345678'", (day,))
        assert client.get("/api/teacher/goal").json()["rows"][0]["fuel"] == mine
        assert client.get("/api/teacher/streaks").json()[0]["fuel"] == mine

    # Removing every line empties the bag; the developer's reset brings the first screen back.
    ali = conn.execute("SELECT * FROM users WHERE phone='01012345678'").fetchone()
    assert fuel.save(conn, ali, []) == [] and fuel.phrases(conn, ali["id"]) == []
    fuel.reset(conn, ali["id"])
    ali = conn.execute("SELECT * FROM users WHERE id=?", (ali["id"],)).fetchone()
    assert fuel.view(conn, ali)["asked"] is False and fuel.view(conn, ali)["first_today"] is True


@pytest.fixture()
def camp_on(monkeypatch):
    monkeypatch.setattr(config, "CAMP_ON", True)

    def at(day):
        monkeypatch.setattr(config, "CAMP_TODAY", day)
    return at


def test_camp_schedule_covers_every_topic_once(conn):
    scheduled = [pair for pairs in camp.day_pairs(conn) for pair in pairs]
    in_bank = {(r["chapter_id"], r["lesson"]) for r in conn.execute(
        "SELECT DISTINCT chapter_id, lesson FROM questions WHERE active = 1")}
    assert len(scheduled) == len(set(scheduled)) == sum(len(orders) for _c, orders, _t in camp.SCHEDULE)
    assert set(scheduled) == in_bank
    assert len(camp.SCHEDULE) == 30 and "امتحان" not in "".join(task for _c, _o, task in camp.SCHEDULE)


def test_camp_days_skip_thursday_and_friday():
    first = camp.day_dates("2027-01-02")
    assert [d.isoformat() for d in (first[0], first[4], first[5], first[29])] == [
        "2027-01-02", "2027-01-06", "2027-01-09", "2027-02-10"]
    assert camp.day_dates("2027-01-09")[29].isoformat() == "2027-02-17"
    assert camp.day_dates("2027-01-16")[29].isoformat() == "2027-02-24"
    from datetime import date
    assert camp.current_day("2027-01-02", date(2027, 1, 1)) == 0
    assert camp.current_day("2027-01-02", date(2027, 1, 8)) == 5  # Friday: still day 5
    assert camp.current_day("2027-01-02", date(2027, 3, 1)) == 30


def test_camp_opens_topics_day_by_day(conn, camp_on):
    uid = make_user(conn, 1)
    camp_on("2027-01-03")
    with pytest.raises(game.GameError, match="اختار دفعتك"):
        game.next_question(conn, uid, None, "new", [])
    camp.choose(conn, uid, "2027-01-09")
    with pytest.raises(game.GameError, match="تبدأ يوم السبت 9 يناير"):
        game.next_question(conn, uid, 1, "new", [])
    with pytest.raises(camp.CampError, match="من المدرس بس"):
        camp.choose(conn, uid, "2027-01-02")
    camp.set_by_teacher(conn, uid, "2027-01-02")

    days = camp.day_pairs(conn)
    opened = set(days[0] + days[1])
    seen = set()
    for _ in range(40):
        q = game.next_question(conn, uid, None, "new", list(seen))
        seen.add(q["id"])
        assert (1, q["lesson"]) in opened
    closed = days[2][0]
    with pytest.raises(game.GameError, match="هتتفتح يوم الاثنين 4 يناير"):
        game.next_question(conn, uid, None, "new", [], [list(closed)])
    with pytest.raises(game.GameError, match="هيتفتح يوم الأربعاء 13 يناير"):
        game.next_question(conn, uid, 2, "new", [])

    listing = {c["id"]: c for c in game.topics(conn, uid)}
    assert not listing[1]["locked"] and listing[2]["locked"]
    assert [t["open"] for t in listing[1]["topics"]][:5] == [True, True, True, True, False]
    assert listing[1]["topics"][4]["opens"] == "الاثنين 4 يناير"

    camp_on("2027-01-08")  # Friday of the first week: the five days so far stay open
    assert len(camp.open_pairs(conn, uid)) == sum(len(d) for d in days[:5])
    camp_on("2027-03-01")
    assert len(camp.open_pairs(conn, uid)) == sum(len(d) for d in days)


def test_camp_progress_and_api(conn, camp_on):
    camp_on("2027-01-04")
    client = TestClient(app)
    assert client.post("/api/register", json={"name": "طالب المعسكر", "phone": "01000009999", "password": "secret1"}).status_code == 200
    me = client.get("/api/me").json()
    assert me["camp"]["batch"] == "" and len(me["camp"]["batches"]) == 3
    assert client.post("/api/batch", json={"batch": "2027-02-01"}).status_code == 400
    assert client.post("/api/batch", json={"batch": "2027-01-02"}).status_code == 200
    assert client.post("/api/batch", json={"batch": "2027-01-09"}).status_code == 400
    uid = me["id"]
    first_day = camp.day_pairs(conn)[0]
    for chapter_id, lesson in first_day:
        for q in conn.execute("SELECT * FROM questions WHERE chapter_id=? AND lesson=?", (chapter_id, lesson)).fetchall():
            game.answer(conn, uid, q["id"], wrong_choice(q), now=T0)
    view = client.get("/api/me").json()["camp"]
    assert view["day"] == 3 and view["label"] == "دفعة 2 يناير"
    d1, d2, d4, d9 = (view["days"][i] for i in (0, 1, 3, 8))
    assert d1["finished"] and d1["done"] == d1["total"] > 0
    assert d2["open"] and not d2["finished"] and d2["done"] == 0
    assert not d4["open"] and d9["review"] and not d9["finished"]
    assert view["days"][2]["today"]

    teacher_id = make_user(conn, 77, role="teacher")
    boss = TestClient(app)
    boss.cookies.set("hg_session", auth.new_session(conn, teacher_id))
    found = boss.get("/api/teacher/students", params={"q": "المعسكر"}).json()
    assert [s["id"] for s in found] == [uid] and found[0]["batch"] == "2027-01-02"
    assert boss.post(f"/api/teacher/students/{uid}/batch", json={"batch": "2027-01-16"}).status_code == 200
    assert client.get("/api/me").json()["camp"]["day"] == 0
    counts = {c["id"]: c["students"] for c in boss.get("/api/teacher/overview").json()["camp"]}
    assert counts["2027-01-16"] == 1 and counts["2027-01-02"] == 0
    assert game.next_question(conn, teacher_id, None, "new", []) is not None  # the teacher is never limited


def test_guest_cannot_join_an_older_batch(conn, camp_on):
    camp_on("2027-01-12")  # the 2 and 9 January batches are running
    guest = auth.create_guest(conn)
    with pytest.raises(camp.CampError, match="بدأت قبل كده"):
        camp.choose(conn, guest, "2027-01-02")
    assert [b["closed"] for b in camp.view(conn, conn.execute("SELECT * FROM users WHERE id=?", (guest,)).fetchone())["batches"]] == [True, False, False]
    camp.choose(conn, guest, "2027-01-09")
    student = make_user(conn, 5)
    camp.choose(conn, student, "2027-01-02")  # a registered student still may
    camp_on("2027-01-01")
    assert camp.guest_batches(camp._today()) == camp.BATCHES  # before any batch starts all three are open to a guest


def test_developer_link_pretends_a_day_for_one_account(conn, camp_on, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    camp_on("2026-12-31")
    me, other = make_user(conn, 1), make_user(conn, 2)
    for uid in (me, other):
        camp.choose(conn, uid, "2027-01-02")
    client = TestClient(app)
    client.cookies.set("hg_session", auth.new_session(conn, me))
    assert client.post("/api/dev", json={"key": "wrong", "today": "2027-01-02"}).status_code == 400
    assert client.post("/api/dev", json={"key": camp.dev_key(), "today": "2 يناير"}).status_code == 400
    assert client.post("/api/dev", json={"key": camp.dev_key(), "today": "2027-01-02"}).status_code == 200
    assert len(camp.open_pairs(conn, me)) == len(camp.day_pairs(conn)[0]) and camp.open_pairs(conn, other) == set()
    profile = client.get("/api/me").json()
    assert profile["dev_today"] == "2027-01-02" and profile["camp"]["day"] == 1 and profile["camp"]["days"][0]["today"]
    assert client.post("/api/dev", json={"key": camp.dev_key(), "today": "", "reset_batch": True}).status_code == 200
    profile = client.get("/api/me").json()
    assert profile["dev_today"] == "" and profile["camp"]["batch"] == ""


# ---------------------------------------------------------------- arriving from the teaching platform

def lesson_pass(student=19360, item=1495, expires=None):
    text = f"402.12.{student}.0.{item}.{expires or int(time.time()) + 3600}"
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=") + "." + "s" * 43


@pytest.fixture()
def lesson(conn, monkeypatch):
    """The platform answers for a genuine pass; `lesson.refuse` makes it refuse."""
    calls = types.SimpleNamespace(refuse=False, page='<script>var s={"name":"\\u0623\\u062d\\u0645\\u062f \\u0639\\u0644\\u064a"}</script>')

    def fetch(_pass):
        if calls.refuse:
            raise platform.PlatformError("refused")
        return calls.page
    monkeypatch.setattr(platform, "_fetch_lesson", fetch)
    return calls


def test_platform_student_gets_one_account(conn, lesson):
    client = TestClient(app)
    body = {"pass": lesson_pass(), "name": "أحمد علي"}
    token = client.post("/api/platform/enter", json=body).json()["token"]
    again = TestClient(app).post("/api/platform/enter", json=body).json()["token"]
    assert token != again
    rows = conn.execute("SELECT name, role, platform_id FROM users").fetchall()
    assert [tuple(r) for r in rows] == [("أحمد علي", "student", 19360)]
    # The token works alone, with no cookie: that is all a page in the locked frame has.
    me = TestClient(app).get("/api/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["name"] == "أحمد علي" and me["platform"] is True
    assert TestClient(app).get("/api/me", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_platform_pass_must_be_genuine(conn, lesson):
    client = TestClient(app)

    def enter(value):
        return client.post("/api/platform/enter", json={"pass": value, "name": "أحمد علي"}).status_code
    assert enter(lesson_pass(expires=1_700_000_000)) == 400
    assert enter(lesson_pass(item=999)) == 400
    assert enter("junk") == enter("../../etc/passwd") == enter("") == 400
    lesson.refuse = True
    assert enter(lesson_pass()) == 400
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0


def test_platform_name_is_not_taken_from_the_browser(conn, lesson):
    TestClient(app).post("/api/platform/enter", json={"pass": lesson_pass(), "name": "اسم مزوّر"})
    assert conn.execute("SELECT name FROM users").fetchone()["name"] == "طالب 19360"


def test_platform_course_decides_the_batch_once(conn, lesson, monkeypatch):
    monkeypatch.setitem(config.PLATFORM_ITEMS, 7001, camp.BATCHES[1])
    uid = platform.enter(conn, lesson_pass(item=7001), "أحمد علي")
    assert camp.user_batch(conn, uid)[0] == camp.BATCHES[1]
    camp.set_by_teacher(conn, uid, camp.BATCHES[2])
    platform.enter(conn, lesson_pass(item=7001), "أحمد علي")
    assert camp.user_batch(conn, uid)[0] == camp.BATCHES[2]


def test_locked_frame_may_call_and_keep(conn, lesson):
    client = TestClient(app)
    ok = client.options("/api/me", headers={"Origin": "null", "Access-Control-Request-Method": "GET",
                                            "Access-Control-Request-Headers": "authorization"})
    assert ok.headers["access-control-allow-origin"] == "null" and "access-control-allow-credentials" not in ok.headers
    other = client.get("/", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in other.headers
    client.post("/api/platform/enter", json={"pass": lesson_pass(), "name": "أحمد علي"})
    assert client.post("/api/keep", json={"key": "hg_pause_1", "value": "{}"}).status_code == 200
    assert client.get("/api/me").json()["kept"] == {"hg_pause_1": "{}"}
    assert client.post("/api/keep", json={"key": "other", "value": "x"}).status_code == 400
    assert client.post("/api/keep", json={"key": "hg_sound", "value": "x" * 20_001}).status_code == 400
    client.post("/api/keep", json={"key": "hg_pause_1", "value": None})
    assert client.get("/api/me").json()["kept"] == {}


# ---------------------------------------------------------------- the result shows at the tap, the save follows

def test_result_travels_scrambled_with_the_question(conn, lesson):
    client = TestClient(app)
    client.post("/api/platform/enter", json={"pass": lesson_pass(), "name": "أحمد علي"})
    q = client.post("/api/question/next", json={}).json()["question"]
    row = conn.execute("SELECT correct, explanation FROM questions WHERE id=?", (q["id"],)).fetchone()
    raw = base64.b64decode(q["sealed"])
    key = json.loads(bytes(b ^ raw[i % 16] for i, b in enumerate(raw[16:])).decode())
    assert key["c"] == row["correct"] and key["e"] == row["explanation"]
    assert "correct" not in q and "explanation" not in q


def test_same_tap_sent_twice_counts_once(conn, lesson):
    client = TestClient(app)
    client.post("/api/platform/enter", json={"pass": lesson_pass(), "name": "أحمد علي"})
    q = client.post("/api/question/next", json={}).json()["question"]
    body = {"question_id": q["id"], "choice": 0, "tag": "7-1"}
    first = client.post("/api/answer", json=body).json()
    assert first["today_answers"] == 1
    assert client.post("/api/answer", json=body).json()["repeat"] is True
    assert conn.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] == 1
    assert client.post("/api/answer", json=body | {"tag": "7-2"}).json()["today_answers"] == 2


def test_platform_student_adds_a_phone_the_teacher_sees(conn, lesson):
    client = TestClient(app)
    client.post("/api/register", json={"name": "علي حسن", "phone": "01012345678", "password": "secret1"})
    assert client.get("/api/me").json()["phone"] == "01012345678"
    refused = client.post("/api/phone", json={"phone": "01099999999"})
    assert refused.status_code == 400 and "رقم الدخول" in refused.json()["detail"]

    student = TestClient(app)
    student.post("/api/platform/enter", json={"pass": lesson_pass(), "name": "أحمد علي"})
    assert student.get("/api/me").json()["phone"] == ""
    assert student.post("/api/phone", json={"phone": "0123"}).status_code == 400
    # Arabic digits are fine, and a number another account signs in with is not taken from it.
    assert student.post("/api/phone", json={"phone": "٠١٠١٢٣٤٥٦٧٨"}).json() == {"phone": "01012345678"}
    student.post("/api/platform/enter", json={"pass": lesson_pass(), "name": "أحمد علي"})
    assert student.get("/api/me").json()["phone"] == "01012345678"
    assert client.post("/api/login", json={"phone": "01012345678", "password": "secret1"}).status_code == 200
    assert {s["name"] for s in camp.find_students(conn, "01012345678")} == {"علي حسن", "أحمد علي"}


def test_camp_lessons_give_a_known_batch():
    """A lesson linked to a batch that does not exist would stop its students at the door."""
    assert config.PLATFORM_ITEMS[1523] == camp.BATCHES[0]
    assert all(batch == "" or batch in camp.BATCHES for batch in config.PLATFORM_ITEMS.values())


def test_achievement_tab_ticks(conn, monkeypatch):
    """The days show with the schedule's lock off, the lesson is ticked by hand and the solving by answering."""
    monkeypatch.setattr(config, "CAMP_TODAY", "2027-01-12")  # day 9 of the 2 January batch: a revision day
    client = TestClient(app)
    assert client.post("/api/register", json={"name": "طالب الإنجاز", "phone": "01000008888", "password": "secret1"}).status_code == 200
    me = client.get("/api/me").json()
    assert me["camp"] is None  # the lock is off, and it stays off
    mark = lambda day, kind, on=True: client.post("/api/plan/mark", json={"day": day, "kind": kind, "on": on}).status_code  # noqa: E731
    plan = client.get("/api/plan").json()
    assert plan["batch"] == "" and len(plan["batches"]) == 3 and mark(1, "watch") == 400
    assert client.post("/api/batch", json={"batch": "2027-01-02"}).status_code == 200
    assert mark(1, "watch") == 200 and mark(1, "watch") == 200 and mark(2, "watch") == 200 and mark(2, "watch", False) == 200
    assert mark(9, "solve") == 200 and mark(9, "watch") == 200
    assert [mark(1, "solve"), mark(10, "watch"), mark(31, "watch"), mark("1", "watch"), mark(1, "other")] == [400] * 5
    for chapter_id, lesson in camp.day_pairs(conn)[0]:
        for q in conn.execute("SELECT * FROM questions WHERE chapter_id=? AND lesson=? AND active=1", (chapter_id, lesson)).fetchall():
            game.answer(conn, me["id"], q["id"], wrong_choice(q), now=T0)
    days = client.get("/api/plan").json()["days"]
    assert [d["n"] for d in days] == list(range(1, 10)) and days[8]["today"]  # chapter one only
    assert [d["n"] for d in days if d["watched"]] == [1, 9] and [d["n"] for d in days if d["solved"]] == [1, 9]
    assert [d["n"] for d in days if d["fresh"]] == [1]  # celebrated once, and never for a day ticked by hand
    assert not any(d["fresh"] for d in client.get("/api/plan").json()["days"])
    teacher = TestClient(app)
    teacher.cookies.set("hg_session", auth.new_session(conn, make_user(conn, 78, role="teacher")))
    assert teacher.get("/api/plan").status_code == 403


def test_points_give_titles_and_symbols(conn):
    def earned(before, after):
        ev = game.rank_event(before, after)
        return ev and (ev["at"], ev["title"], ev["sign"])

    assert earned(8, 9) is None and earned(10, 11.5) is None
    assert earned(9, 10) == (10, "", "⭐") and earned(9.5, 11) == (10, "", "⭐")
    assert earned(49, 50) == (50, "منطلق بقوة", "") and earned(199.5, 201) == (200, "دايس بنزين", "")
    assert [earned(n - 1, n)[2] for n in (210, 250, 260, 300, 350, 390)] == ["⭐", "🚀", "⭐", "👑", "💎", "⭐"]
    assert earned(1999, 2000)[1] == "أسطورة الكيمياء"
    assert len(config.RANKS) == 11 and list(config.RANKS) == sorted(config.RANKS)

    uid = make_user(conn, 1)
    seen = []
    for q in questions(conn, 1)[:12]:
        out = game.answer(conn, uid, q["id"], q["correct"])
        seen.append([e["at"] for e in out["events"] if e["kind"] == "rank"])
    assert seen == [[]] * 9 + [[10]] + [[]] * 2
    assert boards.period_board(conn, "a", uid)["rows"][0]["points"] == boards.period_board(conn, "d", uid)["points"] == 12
