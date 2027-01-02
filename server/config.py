"""Tunable settings. Every value can be overridden with an environment variable."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("HG_DATA_DIR", ROOT / "data"))
DB_PATH = Path(os.environ.get("HG_DB_PATH", DATA_DIR / "game.db"))
SEED_PATH = ROOT / "server" / "seed_questions.json"
WEB_DIR = ROOT / "web"

HOST = os.environ.get("HG_HOST", "127.0.0.1")
PORT = int(os.environ.get("HG_PORT", "8770"))
TIMEZONE = os.environ.get("HG_TIMEZONE", "Africa/Cairo")

# Answers a student must submit in one day for the day to count in the streak.
DAILY_GOAL = int(os.environ.get("HG_DAILY_GOAL", "10"))
# The daily "how do you find it?" screen starts on this day of use: 2 means the day after the first one.
EXPERIENCE_VISITS = int(os.environ.get("HG_EXPERIENCE_VISITS", "2"))
# Messages one student may send the teacher within 24 hours.
FEEDBACK_PER_DAY = int(os.environ.get("HG_FEEDBACK_PER_DAY", "5"))
# Notifications: the longest reminder a student may set, how often due reminders are checked,
# the longest message the teacher may send, and who push services may contact about this sender
# (a mailto: or https: address; data/push_contact.txt is read when this is empty).
REMINDER_MAX_MINUTES = int(os.environ.get("HG_REMINDER_MAX_MINUTES", "1440"))
REMINDER_CHECK_SECONDS = int(os.environ.get("HG_REMINDER_CHECK_SECONDS", "15"))
BROADCAST_MAX_CHARS = 300
PUSH_CONTACT = os.environ.get("HG_PUSH_CONTACT", "")
# First attempts needed before a student appears on the accuracy board.
ACCURACY_MIN = int(os.environ.get("HG_ACCURACY_MIN", "20"))
# Correct answers in a chapter needed before a student can hold its title.
TITLE_MIN = int(os.environ.get("HG_TITLE_MIN", "5"))
# Correct answers on different days needed to clear a question from the mistakes notebook.
NOTEBOOK_CLEAR_DAYS = 2
# For this many hours after a student's first answer to a question, a wrong repeat adds nothing to the mistakes bank.
NOTEBOOK_QUIET_HOURS = int(os.environ.get("HG_NOTEBOOK_QUIET_HOURS", "48"))

# "Start with a timer": seconds allowed per question, and what a correct answer is worth there.
TIMED_SECONDS = int(os.environ.get("HG_TIMED_SECONDS", "15"))
TIMED_GRACE_SECONDS = 5
TIMED_POINTS = 1.5

# The title a student's total points give, shown beside the name on the boards: (points needed, title).
RANKS = (
    (50, "منطلق بقوة"), (200, "دايس بنزين"), (400, "من غير فرامل"), (600, "متسابق محترف"), (800, "ملك السرعة"),
    (1000, "دماغ ألماظ"), (1200, "كابتن السباق"), (1400, "العبقري"), (1600, "فخر الدفعة"), (1800, "الإمبراطور"),
    (2000, "أسطورة الكيمياء"),
)
# Symbols after the title for the points collected since it, biggest first: (points, symbol, what the student reads).
RANK_SIGNS = (
    (150, "💎", "الرمز بقى ماسة"), (100, "👑", "الرمز بقى تاج"), (50, "🚀", "خمس نجوم بقوا صاروخ"), (10, "⭐", "نجمة جديدة"),
)
RANK_STEP = 10

EXAM_SECONDS_PER_QUESTION = int(os.environ.get("HG_EXAM_SECONDS", "60"))
EXAM_GRACE_SECONDS = 20
EXAM_SIZES = (10, 20, 30)

# The 30-day camp schedule (server/camp.py). HG_CAMP=0 opens every topic again.
# HG_CAMP_TODAY (YYYY-MM-DD) pretends it is that day: for trying the schedule out, never on the live app.
CAMP_ON = os.environ.get("HG_CAMP", "1") == "1"
CAMP_TODAY = os.environ.get("HG_CAMP_TODAY", "")

# Reserve fuel: lines a student writes to remind themselves why they study (server/fuel.py).
# FUEL_PRESETS are the ready-made choices on its screen: change, add or remove lines here, then
# restart the server. A student keeps at most FUEL_MAX lines of FUEL_CHARS characters each, and
# sees one after FUEL_WRONG_RUN wrong answers in a row.
FUEL_PRESETS = (
    "أنا عايز أفرّح ماما",
    "أنا عايز أدخل طب",
    "أنا عايز أبقى مهندس كهربا",
    "أنت تقدر",
)
FUEL_MAX = 3
FUEL_CHARS = 80
FUEL_WRONG_RUN = 3

# The teaching platform (server/platform.py). PLATFORM_ITEMS: the number of each course item that opens the game,
# and the camp batch its students belong to ("" = the student chooses). Any other lesson is refused.
PLATFORM_LESSON_URL = os.environ.get("HG_PLATFORM_LESSON_URL", "https://api.abdullah-habashy.com/v1/academy/scorm")
PLATFORM_ITEMS = {
    1495: "",  # trial lesson in the foundation course 2027
    1523: "2027-01-02",  # camp course of the 2 January batch, day one: after the lesson, before the solutions
}

# Who may come in without the platform: 0 = nobody new (no guests, no new accounts; older accounts still sign in), 1 = anyone.
OPEN_SIGNUP = os.environ.get("HG_OPEN_SIGNUP", "0") == "1"

SESSION_DAYS = 30
BOARD_SIZE = 50
BOARD_CACHE_SECONDS = 20
# Set HG_SECURE_COOKIE=1 when the app is served over HTTPS.
SECURE_COOKIE = os.environ.get("HG_SECURE_COOKIE", "0") == "1"

STREAK_MILESTONES = {
    3: "BMW M4 (٣ أيام متتالية)",
    7: "نيسان GT-R (٧ أيام متتالية)",
    14: "بورش 911 (١٤ يوم متتالي)",
    30: "فيراري (٣٠ يوم متتالي)",
}
COMBO_MILESTONES = {
    5: "انطلاقة قوية (٥ صح ورا بعض)",
    10: "لفة مثالية (١٠ صح ورا بعض)",
    25: "أسرع لفة (٢٥ صح ورا بعض)",
    50: "بطل الحلبة (٥٠ صح ورا بعض)",
}
