"""Build server/seed_questions.json from the "Ideas and their application" board export.

Inputs in tools/source/ (taken from the board's latest cloud version):
  data.json     all idea questions
  deleted.json  numbers of the questions the reviewers deleted on the board
  qedits.json   question edits made on the board, keyed by question number

Run:  python tools/build_questions.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "tools" / "source"
OUT = ROOT / "server" / "seed_questions.json"

CHAPTERS = [
    ("الباب الأول: العناصر الانتقالية", "ملك العناصر الانتقالية"),
    ("الباب الثاني: التحليل الكيميائي", "خبير التحليل الكيميائي"),
    ("الباب الثالث: الاتزان الكيميائي", "سيّد الاتزان"),
    ("الباب الرابع: الكيمياء الكهربية", "ملك الكيمياء الكهربية"),
]


def main() -> None:
    for name in ("data.json", "deleted.json", "qedits.json"):
        if not (SRC / name).exists():
            print(f"ERROR: missing input file {SRC / name}")
            sys.exit(1)
    data = json.loads((SRC / "data.json").read_text(encoding="utf-8"))
    deleted = set(json.loads((SRC / "deleted.json").read_text(encoding="utf-8")))
    qedits = json.loads((SRC / "qedits.json").read_text(encoding="utf-8"))

    chapters = [{"id": i + 1, "name": name, "title": title, "questions": []} for i, (name, title) in enumerate(CHAPTERS)]
    by_name = {c["name"]: c for c in chapters}
    skipped = edited = 0
    for row in sorted(data, key=lambda r: r["n"]):
        if row["n"] in deleted:
            skipped += 1
            continue
        edit = qedits.get(str(row["n"]))
        if edit:
            row = {**row, "q": edit["q"], "o": edit["o"], "a": edit["a"]}
            edited += 1
        if row["c"] not in by_name:
            print(f"ERROR: question {row['n']} has an unknown chapter: {row['c']}")
            sys.exit(1)
        if len(row["o"]) != 4 or not 0 <= row["a"] < 4:
            print(f"ERROR: question {row['n']} needs 4 options and an answer index 0-3")
            sys.exit(1)
        extra = {}
        if row.get("e"):
            extra["eq"] = row["e"]
        if row.get("qg"):
            extra["qg"] = row["qg"]
        if row.get("og"):
            if len(row["og"]) != 4:
                print(f"ERROR: question {row['n']} has {len(row['og'])} option graphs instead of 4")
                sys.exit(1)
            extra["og"] = row["og"]
        question = {
            "id": f"idea-{row['n']}", "lesson": row["s"], "text": row["q"],
            "options": [str(o) for o in row["o"]], "correct": row["a"], "explanation": row["i"],
        }
        if extra:
            question["extra"] = extra
        by_name[row["c"]]["questions"].append(question)
    OUT.write_text(json.dumps({"chapters": chapters}, ensure_ascii=False, indent=0), encoding="utf-8")
    total = sum(len(c["questions"]) for c in chapters)
    print(f"Wrote {total} questions to {OUT} ({skipped} deleted on the board were left out, {edited} board edits applied)")
    for c in chapters:
        print(f"  chapter {c['id']}: {len(c['questions'])} questions")


if __name__ == "__main__":
    main()
