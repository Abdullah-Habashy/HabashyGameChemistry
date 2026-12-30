"""HTTP API and static pages. Run with: python -m server.main"""
import sys
from contextlib import asynccontextmanager

from fastapi import Body, Cookie, Depends, FastAPI, HTTPException, Query, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import auth, boards, config, db, game
from .timeutil import now_ts

COOKIE = "hg_session"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="Habashy Chemistry Game", lifespan=lifespan, docs_url=None, redoc_url=None)


def get_conn():
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


def current_user(conn=Depends(get_conn), token: str | None = Cookie(default=None, alias=COOKIE)):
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
async def user_error(_request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=400)


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE, token, max_age=config.SESSION_DAYS * 86400, httponly=True, samesite="lax",
        secure=config.SECURE_COOKIE,
    )


# ---------------------------------------------------------------- accounts

@app.post("/api/register")
def register(response: Response, data: dict = Body(...), conn=Depends(get_conn),
             token: str | None = Cookie(default=None, alias=COOKIE)):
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
    _set_cookie(response, auth.new_session(conn, auth.create_guest(conn)))
    return {"ok": True}


@app.post("/api/login")
def login(response: Response, data: dict = Body(...), conn=Depends(get_conn)):
    user_id = auth.login(conn, data.get("phone", ""), data.get("password", ""))
    _set_cookie(response, auth.new_session(conn, user_id))
    return {"ok": True}


@app.post("/api/logout")
def logout(response: Response, conn=Depends(get_conn), token: str | None = Cookie(default=None, alias=COOKIE)):
    if token:
        conn.execute("DELETE FROM sessions WHERE token=?", (token,))
    response.delete_cookie(COOKIE)
    return {"ok": True}


@app.get("/api/me")
def me(user=Depends(current_user), conn=Depends(get_conn)):
    return boards.profile(conn, user)


@app.get("/api/notifications")
def notifications(user=Depends(current_user), conn=Depends(get_conn)):
    rows = conn.execute(
        "SELECT id, kind, text, ts, is_read FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 40",
        (user["id"],),
    ).fetchall()
    conn.execute("UPDATE notifications SET is_read=1 WHERE user_id=? AND is_read=0", (user["id"],))
    return [dict(r) for r in rows]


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
    result = game.answer(conn, user["id"], int(data["question_id"]), data["choice"], timed=bool(data.get("timed")))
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


@app.get("/api/teacher/streaks")
def teacher_streaks(_user=Depends(teacher), conn=Depends(get_conn)):
    return boards.teacher_streaks(conn)


# ---------------------------------------------------------------- pages

@app.get("/")
def index():
    return FileResponse(config.WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})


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
