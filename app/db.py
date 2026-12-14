"""SQLite WAL database layer & SQL migration runner (PostgreSQL-portable schema)."""

from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


class Database:
    def __init__(self, db_path: Path | str) -> None:
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._apply_migrations()
        if self.path.exists():
            self.path.chmod(0o600)

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(str(self.path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA busy_timeout = 15000")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _apply_migrations(self) -> None:
        with self.connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at REAL NOT NULL)"
            )
            applied = {r["version"] for r in db.execute("SELECT version FROM schema_migrations").fetchall()}
            for sql_file in sorted(MIGRATIONS_DIR.glob("*.sql")):
                ver = sql_file.stem
                if ver in applied:
                    continue
                db.executescript(sql_file.read_text(encoding="utf-8"))
                db.execute("INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES(?, ?)", (ver, time.time()))
