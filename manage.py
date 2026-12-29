"""Admin commands.

  python manage.py create-teacher "Full Name" 01012345678
  python manage.py import-questions path\\to\\questions.json [--replace]
      --replace also switches off every question that is not in the file
  python manage.py reset-password 01012345678
"""
import getpass
import sys

from server import auth, config, db


def _ask_password() -> str:
    password = getpass.getpass("Password (6+ characters, hidden while typing): ")
    if password != getpass.getpass("Repeat the password: "):
        print("ERROR: the two passwords are different. Nothing was changed.")
        sys.exit(1)
    return password


def main() -> None:
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        sys.exit(1)
    db.init_db()
    conn = db.connect()
    command = args[0]
    try:
        if command == "create-teacher" and len(args) == 3:
            user_id = auth.create_user(conn, args[1], args[2], _ask_password(), role="teacher")
            print(f"Teacher account #{user_id} created. Log in with phone {auth.normalize_phone(args[2])}.")
        elif command == "import-questions" and len(args) in (2, 3) and args[2:] in ([], ["--replace"]):
            written = db.import_questions(conn, args[1], replace=len(args) == 3)
            active = conn.execute("SELECT COUNT(*) FROM questions WHERE active=1").fetchone()[0]
            print(f"Imported or updated {written} questions into {config.DB_PATH}. Active questions now: {active}")
        elif command == "reset-password" and len(args) == 2:
            phone = auth.normalize_phone(args[1])
            if conn.execute("SELECT 1 FROM users WHERE phone=?", (phone,)).fetchone() is None:
                print(f"ERROR: no account with phone {phone} in {config.DB_PATH}")
                sys.exit(1)
            password = _ask_password()
            if len(password) < 6:
                print("ERROR: the password needs at least 6 characters. Nothing was changed.")
                sys.exit(1)
            conn.execute("UPDATE users SET pw_hash=? WHERE phone=?", (auth.hash_password(password), phone))
            conn.execute("DELETE FROM sessions WHERE user_id=(SELECT id FROM users WHERE phone=?)", (phone,))
            print(f"Password changed for {phone}. Old logins were signed out.")
        else:
            print(__doc__)
            sys.exit(1)
    except auth.AuthError:
        # AuthError texts are Arabic UI strings; the console gets the same rules in English.
        print("ERROR: the account was not created. Check: the name has two words (5-40 characters), "
              "the phone is 11 digits starting with 010/011/012/015 and is not already registered, "
              "and the password has 6+ characters.")
        sys.exit(1)
    except ValueError as exc:
        print(f"ERROR: {exc}")
        sys.exit(1)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
