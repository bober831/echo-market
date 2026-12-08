import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path


class Store:
    def __init__(self, path):
        self.path = path
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    def initialize(self):
        with closing(self.connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            with db:
                db.executescript("""
                    CREATE TABLE IF NOT EXISTS users(
                        user_id INTEGER PRIMARY KEY,
                        created_at TEXT DEFAULT CURRENT_TIMESTAMP
                    );
                    CREATE TABLE IF NOT EXISTS filters(
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        name TEXT NOT NULL,
                        criteria TEXT NOT NULL,
                        enabled INTEGER NOT NULL DEFAULT 1,
                        created_at TEXT DEFAULT CURRENT_TIMESTAMP
                    );
                    CREATE INDEX IF NOT EXISTS idx_filters_user ON filters(user_id);
                    CREATE TABLE IF NOT EXISTS seen_items(
                        item_key TEXT PRIMARY KEY,
                        item_json TEXT NOT NULL,
                        first_seen TEXT DEFAULT CURRENT_TIMESTAMP
                    );
                    CREATE TABLE IF NOT EXISTS observations(
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        item_key TEXT NOT NULL,
                        price REAL,
                        currency TEXT,
                        observed_at TEXT DEFAULT CURRENT_TIMESTAMP
                    );
                    CREATE INDEX IF NOT EXISTS idx_observations_item ON observations(item_key);
                    CREATE TABLE IF NOT EXISTS initialized_sources(
                        source_key TEXT PRIMARY KEY,
                        initialized_at TEXT DEFAULT CURRENT_TIMESTAMP
                    );
                    CREATE TABLE IF NOT EXISTS monitor_state(
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    );
                """)

    def _execute(self, callback):
        with closing(self.connect()) as db:
            with db:
                return callback(db)

    def ensure_user(self, uid):
        return self._execute(lambda db: db.execute(
            "INSERT OR IGNORE INTO users(user_id) VALUES (?)", (uid,)
        ))

    def add_filter(self, uid, name, criteria):
        self.ensure_user(uid)
        limit = max(1, int(os.getenv("MAX_ACTIVE_FILTERS", "10")))
        def write(db):
            active = db.execute(
                "SELECT COUNT(*) FROM filters WHERE user_id=? AND enabled=1", (uid,)
            ).fetchone()[0]
            if active >= limit:
                raise ValueError(f"Достигнут лимит активных фильтров: {limit}.")
            cur = db.execute(
                "INSERT INTO filters(user_id,name,criteria) VALUES (?,?,?)",
                (uid, name, json.dumps(criteria, ensure_ascii=False))
            )
            return cur.lastrowid
        return self._execute(write)

    def list_filters(self, uid):
        with closing(self.connect()) as db:
            return db.execute(
                "SELECT id,name,criteria,enabled FROM filters WHERE user_id=? ORDER BY id",
                (uid,)
            ).fetchall()

    def all_enabled_filters(self):
        with closing(self.connect()) as db:
            return db.execute(
                "SELECT id,user_id,name,criteria FROM filters WHERE enabled=1 ORDER BY user_id,id"
            ).fetchall()

    def update_filter(self, uid, fid, name, criteria):
        return self._execute(lambda db: db.execute(
            "UPDATE filters SET name=?,criteria=? WHERE id=? AND user_id=?",
            (name, json.dumps(criteria, ensure_ascii=False), fid, uid)
        ).rowcount > 0)

    def set_filter_enabled(self, uid, fid, enabled):
        return self._execute(lambda db: db.execute(
            "UPDATE filters SET enabled=? WHERE id=? AND user_id=?",
            (int(enabled), fid, uid)
        ).rowcount > 0)

    def delete_filter(self, uid, fid):
        return self._execute(lambda db: db.execute(
            "DELETE FROM filters WHERE id=? AND user_id=?", (fid, uid)
        ).rowcount > 0)

    def remember_item(self, key, item):
        payload = json.dumps(item, ensure_ascii=False, default=str)
        def write(db):
            cur = db.execute(
                "INSERT OR IGNORE INTO seen_items(item_key,item_json) VALUES (?,?)",
                (key, payload)
            )
            if not cur.rowcount:
                db.execute("UPDATE seen_items SET item_json=? WHERE item_key=?", (payload, key))
            return cur.rowcount == 1
        return self._execute(write)

    def record_price(self, key, item):
        try:
            price = float(item.get("price")) if item.get("price") is not None else None
        except (TypeError, ValueError):
            price = None
        currency = item.get("currency")
        def write(db):
            previous = db.execute(
                "SELECT price,currency FROM observations WHERE item_key=? ORDER BY id DESC LIMIT 1",
                (key,)
            ).fetchone()
            if previous and previous["price"] == price and previous["currency"] == currency:
                return False
            db.execute(
                "INSERT INTO observations(item_key,price,currency) VALUES (?,?,?)",
                (key, price, currency)
            )
            return True
        return self._execute(write)

    def process_items(self, items):
        """Persist a whole polling batch in one SQLite transaction."""
        new_keys = set()
        def write(db):
            for item in items:
                key = item.get("_key")
                if not key:
                    continue
                payload = json.dumps(item, ensure_ascii=False, default=str)
                cur = db.execute(
                    "INSERT OR IGNORE INTO seen_items(item_key,item_json) VALUES (?,?)",
                    (key, payload)
                )
                if cur.rowcount == 1:
                    new_keys.add(key)
                else:
                    db.execute("UPDATE seen_items SET item_json=? WHERE item_key=?", (payload, key))
                try:
                    price = float(item.get("price")) if item.get("price") is not None else None
                except (TypeError, ValueError):
                    price = None
                currency = item.get("currency")
                previous = db.execute(
                    "SELECT price,currency FROM observations WHERE item_key=? ORDER BY id DESC LIMIT 1",
                    (key,)
                ).fetchone()
                if not previous or previous["price"] != price or previous["currency"] != currency:
                    db.execute(
                        "INSERT INTO observations(item_key,price,currency) VALUES (?,?,?)",
                        (key, price, currency)
                    )
        self._execute(write)
        return new_keys

    def source_initialized(self, source_key):
        with closing(self.connect()) as db:
            return db.execute(
                "SELECT 1 FROM initialized_sources WHERE source_key=?", (source_key,)
            ).fetchone() is not None

    def mark_source_initialized(self, source_key):
        return self._execute(lambda db: db.execute(
            "INSERT OR IGNORE INTO initialized_sources(source_key) VALUES (?)", (source_key,)
        ).rowcount > 0)

    def set_monitor_value(self, key, value):
        return self._execute(lambda db: db.execute(
            "INSERT INTO monitor_state(key,value) VALUES (?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value))
        ))

    def get_monitor_value(self, key, default=None):
        with closing(self.connect()) as db:
            row = db.execute("SELECT value FROM monitor_state WHERE key=?", (key,)).fetchone()
            return row["value"] if row else default

    def cleanup_old_data(self, retention_days=30):
        days = max(1, int(retention_days))
        def write(db):
            db.execute("DELETE FROM observations WHERE observed_at < datetime('now', ?)", (f"-{days} days",))
            db.execute("DELETE FROM seen_items WHERE first_seen < datetime('now', ?)", (f"-{days} days",))
            return db.total_changes
        return self._execute(write)

    def disable_user_filters(self, uid):
        return self._execute(lambda db: db.execute(
            "UPDATE filters SET enabled=0 WHERE user_id=?", (uid,)
        ).rowcount)

    def counts(self):
        with closing(self.connect()) as db:
            users = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            filters = db.execute("SELECT COUNT(*) FROM filters WHERE enabled=1").fetchone()[0]
            items = db.execute("SELECT COUNT(*) FROM seen_items").fetchone()[0]
            return {"users": users, "filters": filters, "items": items}

    def analytics(self):
        with closing(self.connect()) as db:
            total = db.execute("SELECT COUNT(*) FROM seen_items").fetchone()[0]
            rows = db.execute("""
                SELECT currency, COUNT(*), MIN(price), AVG(price), MAX(price)
                FROM observations o
                WHERE price IS NOT NULL
                  AND id=(SELECT MAX(o2.id) FROM observations o2 WHERE o2.item_key=o.item_key)
                GROUP BY currency
            """).fetchall()
            priced = sum(row[1] for row in rows)
            return total, priced, rows
