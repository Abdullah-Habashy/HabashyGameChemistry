"""HTTP API and static pages. Run with: python -m server.main"""
import sys
import threading
from contextlib import asynccontextmanager

from fastapi import Body, Cookie, Depends, FastAPI, Header, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import auth, boards, camp, config, db, fuel, game, platform, push
from .timeutil import day_key, now_ts, today

COOKIE = "hg_session"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    stop = threading.Event()
    push.start_scheduler(stop)
    yield
    stop.set()


app = FastAPI(title="Habashy Chemistry Game", lifespan=lifespan, docs_url=None, redoc_url=None)
# The platform shows its lessons in a locked frame, where a page has no origin ("null") and no cookies.
# Such a page signs in with a token in a header; cookies are never accepted from it.
app.add_middleware(CORSMiddleware, allow_origins=["null"], allow_credentials=False, allow_methods=["GET", "POST"],
                   allow_headers=["Authorization", "Content-Type"], max_age=86400)


def get_conn():
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


def session_token(cookie: str | None = Cookie(default=None, alias=COOKIE), authorization: str | None = Header(default=None)):
    if authorization and authorization.startswith("Bearer "):
        return authorization[7:]
    return cookie


def current_user(conn=Depends(get_conn), token: str | None = Depends(session_token)):
    user = auth.user_for_token(conn, token)
    if user is None:
        raise HTTPException(401, "انتهت جلسة الدخول. سجّل دخولك من جديد.")
    return user


def student(user=Depends(current_user)):
    if user["role"] not in ("student", "guest"):
        raise HTTPException(403, "حساب المدرس للمتابعة فقط ولا يحل الأسئلة. ادخل بحساب طالب للتجربة.")
    return user


def teacher(user=Depends(current_user)):
    if user["role"] != "teacher":
        raise HTTPException(403, "الصفحة دي لحساب المدرس فقط.")
    return user


@app.exception_handler(auth.AuthError)
@app.exception_handler(game.GameError)
@app.exception_handler(push.PushError)
@app.exception_handler(camp.CampError)
@app.exception_handler(fuel.FuelError)
@app.exception_handler(platform.PlatformError)
async def user_error(_request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=400)


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE, token, max_age=config.SESSION_DAYS * 86400, httponly=True, samesite="lax",
        secure=config.SECURE_COOKIE,
    )


# ---------------------------------------------------------------- accounts

def _need_open_signup() -> None:
    if not config.OPEN_SIGNUP:
        raise HTTPException(403, "الدخول من المنصة بس. افتح درس «سباق الكيمياء» من حسابك على المنصة.")


@app.get("/api/entry")
def entry():
    """What the sign-in screen may offer."""
    return {"signup": config.OPEN_SIGNUP}


@app.post("/api/register")
def register(response: Response, data: dict = Body(...), conn=Depends(get_conn),
             token: str | None = Cookie(default=None, alias=COOKIE)):
    _need_open_signup()
    details = (data.get("name", ""), data.get("phone", ""), data.get("password", ""))
    visitor = auth.user_for_token(conn, token)
    if visitor is not None and visitor["role"] == "guest":
        auth.upgrade_guest(conn, visitor["id"], *details)  # keeps what the guest already solved
        return {"ok": True}
    user_id = auth.create_user(conn, *details)
    _set_cookie(response, auth.new_session(conn, user_id))
    return {"ok": True}


@app.post("/api/guest")
def guest(response: Response, conn=Depends(get_conn)):
    _need_open_signup()
    _set_cookie(response, auth.new_session(conn, auth.create_guest(conn)))
    return {"ok": True}


@app.post("/api/login")
def login(response: Response, data: dict = Body(...), conn=Depends(get_conn)):
    user_id = auth.login(conn, data.get("phone", ""), data.get("password", ""))
    _set_cookie(response, auth.new_session(conn, user_id))
    return {"ok": True}


@app.post("/api/platform/enter")
def platform_enter(response: Response, data: dict = Body(...), conn=Depends(get_conn)):
    """A student arriving from the platform's lesson. The token is for the locked frame, the cookie for everyone else."""
    token = auth.new_session(conn, platform.enter(conn, str(data.get("pass", "")), data.get("name", "")))
    _set_cookie(response, token)
    return {"token": token}


@app.post("/api/keep")
def keep(data: dict = Body(...), user=Depends(current_user), conn=Depends(get_conn)):
    platform.keep(conn, user["id"], data.get("key"), data.get("value"))
    return {"ok": True}


@app.post("/api/logout")
def logout(response: Response, conn=Depends(get_conn), token: str | None = Depends(session_token)):
    if token:
        conn.execute("DELETE FROM sessions WHERE token=?", (token,))
    response.delete_cookie(COOKIE)
    return {"ok": True}


def _rated_today(conn, user_id: int) -> bool:
    last = conn.execute("SELECT MAX(ts) AS ts FROM feedback WHERE user_id=? AND kind='rating'", (user_id,)).fetchone()["ts"]
    return last is not None and today(last) == today()


@app.get("/api/me")
def me(user=Depends(current_user), conn=Depends(get_conn)):
    conn.execute("INSERT OR IGNORE INTO visits(user_id, day) VALUES(?,?)", (user["id"], day_key(today())))
    profile = boards.profile(conn, user)
    # Asked at the start of each day, once the app has been opened on an earlier day.
    profile["ask_experience"] = (
        user["role"] != "teacher"
        and conn.execute("SELECT COUNT(*) FROM visits WHERE user_id=?", (user["id"],)).fetchone()[0] >= config.EXPERIENCE_VISITS
        and not _rated_today(conn, user["id"])
    )
    reminder = conn.execute("SELECT due_ts FROM reminders WHERE user_id=?", (user["id"],)).fetchone()
    profile["signup"] = config.OPEN_SIGNUP
    profile["platform"] = user["platform_id"] is not None
    profile["phone"] = auth.shown_phone(user)
    profile["kept"] = platform.kept(conn, user["id"])
    profile["reminder_at"] = reminder["due_ts"] if reminder else None
    return profile


@app.post("/api/phone")
def phone(data: dict = Body(...), user=Depends(student), conn=Depends(get_conn)):
    return {"phone": auth.set_contact_phone(conn, user, str(data.get("phone", "")))}


@app.post("/api/batch")
def choose_batch(data: dict = Body(...), user=Depends(student), conn=Depends(get_conn)):
    camp.choose(conn, user["id"], str(data.get("batch", "")))
    return {"ok": True}


@app.get("/api/plan")
def plan(user=Depends(student), conn=Depends(get_conn)):
    """The achievement tab: its days and what the student finished of each."""
    return camp.tab(conn, user)


@app.post("/api/plan/mark")
def plan_mark(data: dict = Body(...), user=Depends(student), conn=Depends(get_conn)):
    camp.mark(conn, user, data.get("day"), data.get("kind"), bool(data.get("on")))
    return {"ok": True}


@app.post("/api/dev")
def dev(data: dict = Body(...), user=Depends(current_user), conn=Depends(get_conn)):
    """Developer link: a trial date and a fresh batch choice, for the caller's own account."""
    pretend = data.get("today")
    camp.dev_set(conn, user["id"], data.get("key", ""), None if pretend is None else str(pretend), bool(data.get("reset_batch")))
    if data.get("reset_fuel"):  # the key was checked just above
        fuel.reset(conn, user["id"])
    return {"ok": True}


@app.post("/api/fuel")
def fuel_save(data: dict = Body(...), user=Depends(student), conn=Depends(get_conn)):
    return {"phrases": fuel.save(conn, user, data.get("phrases"))}


@app.post("/api/fuel/skip")
def fuel_skip(user=Depends(student), conn=Depends(get_conn)):
    fuel.skip(conn, user["id"])
    return {"ok": True}


@app.post("/api/fuel/show")
def fuel_show(data: dict = Body(...), user=Depends(student), conn=Depends(get_conn)):
    return {"text": fuel.show(conn, user, str(data.get("moment", "")))}


@app.get("/api/notifications")
def notifications(user=Depends(current_user), conn=Depends(get_conn)):
    rows = conn.execute(
        "SELECT id, kind, text, ts, is_read FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 40",
        (user["id"],),
    ).fetchall()
    conn.execute("UPDATE notifications SET is_read=1 WHERE user_id=? AND is_read=0", (user["id"],))
    return [dict(r) for r in rows]


# ---------------------------------------------------------------- phone notifications

@app.get("/api/push/key")
def push_key(_user=Depends(current_user)):
    return {"key": push.public_key()}


@app.post("/api/push/subscribe")
def push_subscribe(data: dict = Body(...), user=Depends(current_user), conn=Depends(get_conn)):
    push.subscribe(conn, user["id"], data)
    return {"ok": True}


@app.post("/api/push/unsubscribe")
def push_unsubscribe(data: dict = Body(...), user=Depends(current_user), conn=Depends(get_conn)):
    push.unsubscribe(conn, user["id"], str(data.get("endpoint") or ""))
    return {"ok": True}


@app.post("/api/reminder")
def reminder(data: dict = Body(...), user=Depends(student), conn=Depends(get_conn)):
    try:
        minutes = int(data.get("minutes"))
    except (TypeError, ValueError):
        raise HTTPException(400, f"مدة التذكير لازم تكون رقمًا بالدقايق، والمكتوب: {data.get('minutes')!r}.")
    due = push.set_reminder(conn, user["id"], minutes)
    devices = conn.execute("SELECT COUNT(*) FROM push_subs WHERE user_id=?", (user["id"],)).fetchone()[0]
    return {"reminder_at": due, "devices": devices}


# ---------------------------------------------------------------- playing

def _int_or_none(value) -> int | None:
    return int(value) if value not in (None, "", 0, "0") else None


@app.post("/api/question/next")
def question_next(data: dict = Body(...), user=Depends(student), conn=Depends(get_conn)):
    source = "mistakes" if data.get("source") == "mistakes" else "new"
    question = game.next_question(
        conn, user["id"], _int_or_none(data.get("chapter_id")), source, data.get("exclude") or [],
        _topics(data),
    )
    if question and data.get("timed"):
        game.serve_timed(conn, user["id"], question["id"])
    return {"question": question}


@app.post("/api/question/shown")
def question_shown(data: dict = Body(...), user=Depends(student), conn=Depends(get_conn)):
    """A timed question fetched ahead of time starts its clock when it reaches the screen."""
    try:
        question_id = int(data.get("question_id"))
    except (TypeError, ValueError):
        raise HTTPException(400, f"الطلب غير صحيح: question_id لازم يكون رقمًا، والمرسل: {data.get('question_id')!r}.")
    game.serve_timed(conn, user["id"], question_id)
    return {"ok": True}


def _topics(data: dict) -> list:
    value = data.get("topics") or []
    if not isinstance(value, list):
        raise HTTPException(400, "الطلب غير صحيح: topics لازم تكون قائمة.")
    return value


@app.get("/api/topics")
def topics(user=Depends(student), conn=Depends(get_conn)):
    return game.topics(conn, user["id"])


@app.post("/api/answer")
def answer(data: dict = Body(...), user=Depends(student), conn=Depends(get_conn)):
    if "question_id" not in data or "choice" not in data:
        raise HTTPException(400, "الطلب ناقص: لازم question_id و choice.")
    result = game.answer(conn, user["id"], int(data["question_id"]), data["choice"], timed=bool(data.get("timed")),
                         tag=str(data.get("tag") or "")[:40])
    fresh = conn.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
    today_answers = conn.execute(
        "SELECT answers FROM day_activity WHERE user_id=? ORDER BY day DESC LIMIT 1", (user["id"],)
    ).fetchone()["answers"]
    result.update(today_answers=today_answers, daily_goal=config.DAILY_GOAL, streak=game.current_streak(fresh))
    return result


@app.post("/api/exam/start")
def exam_start(data: dict = Body(...), user=Depends(student), conn=Depends(get_conn)):
    return game.start_exam(
        conn, user["id"], _int_or_none(data.get("chapter_id")), int(data.get("size") or 0), topics=_topics(data)
    )


@app.post("/api/exam/submit")
def exam_submit(data: dict = Body(...), user=Depends(student), conn=Depends(get_conn)):
    answers = data.get("answers")
    if not isinstance(answers, dict) or "exam_id" not in data:
        raise HTTPException(400, "الطلب ناقص: لازم exam_id و answers.")
    return game.submit_exam(conn, user["id"], int(data["exam_id"]), answers)


@app.get("/api/mistakes")
def mistakes(user=Depends(student), conn=Depends(get_conn)):
    return game.notebook(conn, user["id"])


@app.post("/api/report")
def report(data: dict = Body(...), user=Depends(student), conn=Depends(get_conn)):
    note = str(data.get("note") or "").strip()[:500]
    if len(note) < 5:
        raise HTTPException(400, "اكتب وصفًا للخطأ (5 حروف على الأقل) عشان المدرس يعرف يصلّحه.")
    question_id = int(data.get("question_id") or 0)
    if conn.execute("SELECT 1 FROM questions WHERE id=?", (question_id,)).fetchone() is None:
        raise HTTPException(400, f"السؤال رقم {question_id} غير موجود، فلم يُسجَّل البلاغ.")
    conn.execute(
        "INSERT INTO reports(user_id, question_id, note, ts, sure) VALUES(?,?,?,?,?)",
        (user["id"], question_id, note, now_ts(), 0 if data.get("sure") is False else 1),
    )
    return {"ok": True}


FEEDBACK_KINDS = ("suggest", "problem", "complaint")


@app.post("/api/feedback")
def feedback(data: dict = Body(...), user=Depends(student), conn=Depends(get_conn)):
    kind = data.get("kind")
    text = str(data.get("text") or "").strip()[:500]
    if kind == "rating":
        rating = data.get("rating")
        if rating is not None and rating not in (1, 2, 3, 4, 5):
            raise HTTPException(400, "التقييم لازم يكون رقمًا من 1 إلى 5.")
        if not _rated_today(conn, user["id"]):
            # Only a rating that comes with words needs the teacher to read it.
            conn.execute(
                "INSERT INTO feedback(user_id, kind, rating, text, ts, status) VALUES(?,?,?,?,?,?)",
                (user["id"], "rating", rating, text if rating else "", now_ts(), "open" if rating and text else "closed"),
            )
        return {"ok": True}
    if kind not in FEEDBACK_KINDS:
        raise HTTPException(400, f"نوع الرسالة غير معروف: {kind}. المتاح: {', '.join(FEEDBACK_KINDS)}, rating.")
    if len(text) < 5:
        raise HTTPException(400, "اكتب رسالتك (5 حروف على الأقل) عشان المدرس يفهم المطلوب.")
    recent = conn.execute(
        "SELECT COUNT(*) FROM feedback WHERE user_id=? AND kind != 'rating' AND ts > ?", (user["id"], now_ts() - 86400)
    ).fetchone()[0]
    if recent >= config.FEEDBACK_PER_DAY:
        raise HTTPException(400, f"بعت {config.FEEDBACK_PER_DAY} رسائل في آخر 24 ساعة وده الحد الأقصى. ابعت الباقي بكره.")
    conn.execute("INSERT INTO feedback(user_id, kind, text, ts) VALUES(?,?,?,?)", (user["id"], kind, text, now_ts()))
    return {"ok": True}


# ---------------------------------------------------------------- boards

@app.get("/api/board/period/{ptype}")
def board_period(ptype: str, user=Depends(current_user), conn=Depends(get_conn)):
    if ptype not in ("d", "w", "m", "a"):
        raise HTTPException(404, f"لوحة غير معروفة: {ptype}. المتاح: d, w, m, a.")
    return boards.period_board(conn, ptype, user["id"])


@app.get("/api/board/accuracy")
def board_accuracy(user=Depends(current_user), conn=Depends(get_conn)):
    return boards.accuracy_board(conn, user["id"])


@app.get("/api/board/combo")
def board_combo(user=Depends(current_user), conn=Depends(get_conn)):
    return boards.combo_board(conn, user["id"])


@app.get("/api/board/titles")
def board_titles(user=Depends(current_user), conn=Depends(get_conn)):
    return boards.titles_board(conn, user["id"])


@app.get("/api/board/hall")
def board_hall(_user=Depends(current_user), conn=Depends(get_conn)):
    return boards.hall(conn)


# ---------------------------------------------------------------- teacher

@app.get("/api/teacher/overview")
def teacher_overview(_user=Depends(teacher), conn=Depends(get_conn)):
    return boards.teacher_overview(conn)


@app.post("/api/teacher/chapters/{chapter_id}")
def teacher_chapter_lock(chapter_id: int, data: dict = Body(...), _user=Depends(teacher), conn=Depends(get_conn)):
    """Close or open a chapter for students. Its questions and everyone's progress stay as they are."""
    done = conn.execute("UPDATE chapters SET locked=? WHERE id=?", (1 if data.get("locked") else 0, chapter_id))
    if done.rowcount == 0:
        raise HTTPException(404, f"الباب رقم {chapter_id} غير موجود.")
    return {"ok": True, "locked": bool(data.get("locked"))}


@app.get("/api/teacher/students")
def teacher_students(q: str = Query(default=""), _user=Depends(teacher), conn=Depends(get_conn)):
    if len(q.strip()) < 2:
        raise HTTPException(400, "اكتب حرفين على الأقل من اسم الطالب أو رقمين من موبايله.")
    rows = camp.find_students(conn, q)
    lines = fuel.for_users(conn, [r["id"] for r in rows])
    return [r | {"fuel": lines.get(r["id"], [])} for r in rows]


@app.post("/api/teacher/students/{student_id}/batch")
def teacher_student_batch(student_id: int, data: dict = Body(...), _user=Depends(teacher), conn=Depends(get_conn)):
    camp.set_by_teacher(conn, student_id, str(data.get("batch", "")))
    return {"ok": True}


@app.get("/api/teacher/hardest")
def teacher_hardest(chapter_id: int | None = Query(default=None), _user=Depends(teacher), conn=Depends(get_conn)):
    return boards.teacher_hardest(conn, chapter_id or None)


@app.get("/api/teacher/reports")
def teacher_reports(_user=Depends(teacher), conn=Depends(get_conn)):
    return boards.teacher_reports(conn)


@app.post("/api/teacher/reports/{report_id}")
def teacher_report_close(report_id: int, data: dict = Body(...), _user=Depends(teacher), conn=Depends(get_conn)):
    row = conn.execute("SELECT question_id FROM reports WHERE id=?", (report_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"البلاغ رقم {report_id} غير موجود.")
    if data.get("disable_question"):
        conn.execute("UPDATE questions SET active=0 WHERE id=?", (row["question_id"],))
        conn.execute("UPDATE reports SET status='closed' WHERE question_id=?", (row["question_id"],))
    else:
        conn.execute("UPDATE reports SET status='closed' WHERE id=?", (report_id,))
    return {"ok": True}


@app.get("/api/teacher/feedback")
def teacher_feedback(_user=Depends(teacher), conn=Depends(get_conn)):
    return boards.teacher_feedback(conn)


@app.post("/api/teacher/feedback/{feedback_id}")
def teacher_feedback_close(feedback_id: int, _user=Depends(teacher), conn=Depends(get_conn)):
    if conn.execute("UPDATE feedback SET status='closed' WHERE id=?", (feedback_id,)).rowcount == 0:
        raise HTTPException(404, f"الرسالة رقم {feedback_id} غير موجودة.")
    return {"ok": True}


@app.get("/api/teacher/broadcasts")
def teacher_broadcasts(_user=Depends(teacher), conn=Depends(get_conn)):
    return push.teacher_view(conn)


@app.post("/api/teacher/broadcast")
def teacher_broadcast(data: dict = Body(...), _user=Depends(teacher), conn=Depends(get_conn)):
    return push.broadcast(conn, str(data.get("text") or ""))


@app.get("/api/teacher/goal")
def teacher_goal(_user=Depends(teacher), conn=Depends(get_conn)):
    return boards.teacher_goal(conn)


@app.post("/api/teacher/goal/pick")
def teacher_goal_pick(_user=Depends(teacher), conn=Depends(get_conn)):
    return boards.pick_winner(conn)


@app.post("/api/teacher/goal/unpick")
def teacher_goal_unpick(data: dict = Body(...), _user=Depends(teacher), conn=Depends(get_conn)):
    try:
        user_id = int(data.get("user_id"))
    except (TypeError, ValueError):
        raise HTTPException(400, "رقم الطالب ناقص في طلب إلغاء الاختيار.")
    boards.unpick_winner(conn, user_id)
    return {"ok": True}


@app.get("/api/teacher/streaks")
def teacher_streaks(_user=Depends(teacher), conn=Depends(get_conn)):
    return boards.teacher_streaks(conn)


# ---------------------------------------------------------------- pages

@app.get("/")
def index():
    return FileResponse(config.WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})


# The notifications worker must live at the top of the site to receive for every page.
@app.get("/sw.js")
def service_worker():
    return FileResponse(config.WEB_DIR / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=config.WEB_DIR), name="static")


def main() -> None:
    import uvicorn

    if not (config.WEB_DIR / "index.html").exists():
        print(f"ERROR: web page missing: {config.WEB_DIR / 'index.html'}. Restore the 'web' folder.")
        sys.exit(1)
    print(f"Habashy Chemistry Game is starting on http://{config.HOST}:{config.PORT}")
    print(f"Database file: {config.DB_PATH}")
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="warning")


if __name__ == "__main__":
    main()
