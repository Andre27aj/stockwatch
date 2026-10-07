"""Accès SQLite. Volontairement simple : une connexion partagée protégée par un verrou.

Le volume (un utilisateur, quelques dizaines de titres) ne justifie pas un ORM ni un pool.
"""

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    email TEXT,
    settings TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS watchlists (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS watchlist_items (
    watchlist_id INTEGER NOT NULL REFERENCES watchlists(id) ON DELETE CASCADE,
    ticker TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (watchlist_id, ticker)
);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    ticker TEXT NOT NULL,
    type TEXT NOT NULL,
    params TEXT NOT NULL DEFAULT '{}',
    channels TEXT NOT NULL DEFAULT '[]',
    frequency TEXT NOT NULL DEFAULT 'once',
    cooldown_min INTEGER NOT NULL DEFAULT 30,
    active_hours TEXT NOT NULL DEFAULT 'always',
    note TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    state TEXT NOT NULL DEFAULT '{}',
    last_triggered_at REAL,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS alerts_ticker ON alerts(ticker);
CREATE TABLE IF NOT EXISTS alert_events (
    id INTEGER PRIMARY KEY,
    alert_id INTEGER REFERENCES alerts(id) ON DELETE SET NULL,
    ticker TEXT NOT NULL,
    type TEXT NOT NULL,
    triggered_at REAL NOT NULL,
    price REAL NOT NULL,
    payload TEXT NOT NULL DEFAULT '{}',
    delivered_channels TEXT NOT NULL DEFAULT '[]',
    read INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS alert_events_time ON alert_events(triggered_at);
CREATE TABLE IF NOT EXISTS push_subscriptions (
    endpoint TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    keys TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS analyses (
    id INTEGER PRIMARY KEY,
    ticker TEXT NOT NULL,
    created_at REAL NOT NULL,
    trigger TEXT NOT NULL DEFAULT 'manual',
    quant TEXT NOT NULL DEFAULT '{}',
    reports TEXT NOT NULL DEFAULT '{}',
    error TEXT
);
CREATE INDEX IF NOT EXISTS analyses_ticker ON analyses(ticker, created_at);
CREATE TABLE IF NOT EXISTS positions (
    ticker TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    quantity REAL NOT NULL,
    cost_price REAL NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS watch_picks (
    id INTEGER PRIMARY KEY,
    day TEXT NOT NULL,
    rank INTEGER NOT NULL,
    created_at REAL NOT NULL,
    symbol TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    currency TEXT NOT NULL DEFAULT '',
    price REAL,
    theme TEXT NOT NULL,
    score REAL NOT NULL,
    reason TEXT NOT NULL,
    source TEXT NOT NULL,
    model TEXT,
    bench TEXT NOT NULL,
    bench_price REAL,
    outcomes TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS watch_picks_day ON watch_picks(day);
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

JSON_COLUMNS = {"settings", "params", "channels", "state", "payload", "delivered_channels", "keys", "quant", "reports", "outcomes", "estimates", "themes"}

USER_ID = 1  # V1 mono-utilisateur


class Database:
    def __init__(self, path: Path | str):
        self.conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.lock = threading.RLock()
        with self.lock:
            self.conn.executescript(SCHEMA)
            self._migrate()
            self._bootstrap()

    def _migrate(self) -> None:
        """Colonnes ajoutées après coup (les bases existantes n'ont que l'ancien schéma)."""
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(positions)").fetchall()}
        if "isin" not in cols:
            self.conn.execute("ALTER TABLE positions ADD COLUMN isin TEXT NOT NULL DEFAULT ''")
        if "ls_id" not in cols:
            self.conn.execute("ALTER TABLE positions ADD COLUMN ls_id INTEGER")
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(watch_picks)").fetchall()}
        for col in ("estimates", "themes"):
            if col not in cols:
                self.conn.execute(f"ALTER TABLE watch_picks ADD COLUMN {col} TEXT NOT NULL DEFAULT '{{}}'")

    def _bootstrap(self) -> None:
        if not self.one("SELECT id FROM users WHERE id = ?", (USER_ID,)):
            self.execute("INSERT INTO users (id, settings) VALUES (?, '{}')", (USER_ID,))
        if not self.one("SELECT id FROM watchlists WHERE user_id = ?", (USER_ID,)):
            self.execute("INSERT INTO watchlists (user_id, name, position) VALUES (?, 'Ma watchlist', 0)", (USER_ID,))

    @staticmethod
    def _decode(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        d = dict(row)
        for k in JSON_COLUMNS & d.keys():
            if isinstance(d[k], str):
                d[k] = json.loads(d[k])
        return d

    def execute(self, sql: str, params: tuple | dict = ()) -> sqlite3.Cursor:
        with self.lock:
            return self.conn.execute(sql, params)

    def one(self, sql: str, params: tuple | dict = ()) -> dict[str, Any] | None:
        with self.lock:
            return self._decode(self.conn.execute(sql, params).fetchone())

    def all(self, sql: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
        with self.lock:
            return [self._decode(r) for r in self.conn.execute(sql, params).fetchall()]  # type: ignore[misc]

    def kv_get(self, key: str) -> str | None:
        row = self.one("SELECT value FROM kv WHERE key = ?", (key,))
        return row["value"] if row else None

    def kv_set(self, key: str, value: str) -> None:
        self.execute(
            "INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)
