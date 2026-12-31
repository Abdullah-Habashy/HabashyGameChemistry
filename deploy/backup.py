"""Daily copy of the live database (run by /etc/cron.d/kimia-backup). Keeps the last 14 good copies."""
import datetime
import sqlite3
import sys
from pathlib import Path

DB = Path("/var/lib/kimia/game.db")
OUT = Path("/var/lib/kimia/backups")
KEEP = 14

if not DB.exists():
    sys.exit(f"ERROR: database not found: {DB}")
OUT.mkdir(exist_ok=True)
target = OUT / f"game-{datetime.datetime.now(datetime.timezone.utc):%Y%m%d-%H%M%S}.db"
part = target.with_suffix(".part")
source, copy = sqlite3.connect(DB), sqlite3.connect(part)
source.backup(copy)
check = copy.execute("PRAGMA integrity_check").fetchone()[0]
users = copy.execute("SELECT COUNT(*) FROM users").fetchone()[0]
copy.close()
source.close()
if check != "ok":
    part.unlink()
    sys.exit(f"ERROR: the copy failed its integrity check ({check}). Older copies were kept.")
part.rename(target)
for old in sorted(OUT.glob("game-*.db"))[:-KEEP]:
    old.unlink()
print(f"OK {target.name}: {target.stat().st_size} bytes, {users} users")
