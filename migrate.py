from i18n import tr
from pathlib import Path
import sys, sqlite3

root = Path(__file__).resolve().parent


def migrate(base):
    src = Path(base).resolve() / "results.db"
    dest = root / "results.db"
    if not src.is_file() or src == dest:
        raise ValueError(tr("Выберите прежнюю папку с results.db"))
    with sqlite3.connect(src.as_uri() + "?mode=ro", uri=True) as old, sqlite3.connect(dest) as new:
        from core import history
        from lab import rows

        rows()
        old.execute("PRAGMA trusted_schema=OFF")
        copied = 0
        if old.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='experiments'").fetchone():
            new.execute("CREATE TABLE IF NOT EXISTS experiments (payload TEXT NOT NULL)")
            for row in old.execute("SELECT payload FROM experiments ORDER BY rowid"):
                if not new.execute("SELECT 1 FROM experiments WHERE payload=?", row).fetchone():
                    new.execute("INSERT INTO experiments VALUES (?)", row)
                    copied += 1
        for name, fields in [("runs", 9), ("code_runs", 18)]:
            if not old.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone():
                continue
            if len(old.execute(f"PRAGMA table_info({name})").fetchall()) != fields:
                raise ValueError(tr("Неизвестный формат ") + name)
            for row in old.execute("SELECT * FROM " + name):
                if not new.execute(
                    f"SELECT 1 FROM {name} WHERE stamp=? AND model=? AND engine=? AND profile=?", row[:4]
                ).fetchone():
                    new.execute(f"INSERT INTO {name} VALUES (" + ",".join("?" * fields) + ")", row)
                    copied += 1
    return copied


if __name__ == "__main__":
    if len(sys.argv) > 1:
        base = sys.argv[1]
    else:
        from desktop import pick_folder

        base = pick_folder(
            tr("Выберите прежнюю папку программы (imurd AI или LocalAI) с файлом results.db"), root.parent
        )
    if base:
        print(tr("Импортировано строк:"), migrate(base))
