import json
from pathlib import Path
import sqlite3

class Store:
    def __init__(self, path):
        self.path = path
        if path != ':memory:': Path(path).parent.mkdir(parents=True, exist_ok=True)
    def connect(self):
        db=sqlite3.connect(self.path,timeout=30); db.row_factory=sqlite3.Row; return db
    def initialize(self):
        with self.connect() as db:
            db.executescript('''PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS users(user_id INTEGER PRIMARY KEY,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS filters(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,name TEXT NOT NULL,criteria TEXT NOT NULL,enabled INTEGER NOT NULL DEFAULT 1,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE INDEX IF NOT EXISTS idx_filters_user ON filters(user_id);
            CREATE TABLE IF NOT EXISTS seen_items(item_key TEXT PRIMARY KEY,item_json TEXT NOT NULL,first_seen TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS observations(id INTEGER PRIMARY KEY AUTOINCREMENT,item_key TEXT NOT NULL,price REAL,currency TEXT,observed_at TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE INDEX IF NOT EXISTS idx_observations_item ON observations(item_key);''')
    def ensure_user(self,uid):
        with self.connect() as db: db.execute('INSERT OR IGNORE INTO users(user_id) VALUES (?)',(uid,))
    def add_filter(self,uid,name,criteria):
        self.ensure_user(uid)
        with self.connect() as db:
            cur=db.execute('INSERT INTO filters(user_id,name,criteria) VALUES (?,?,?)',(uid,name,json.dumps(criteria,ensure_ascii=False))); return cur.lastrowid
    def list_filters(self,uid):
        with self.connect() as db: return db.execute('SELECT id,name,criteria,enabled FROM filters WHERE user_id=? ORDER BY id',(uid,)).fetchall()
    def all_enabled_filters(self):
        with self.connect() as db: return db.execute('SELECT id,user_id,name,criteria FROM filters WHERE enabled=1').fetchall()
    def update_filter(self,uid,fid,name,criteria):
        with self.connect() as db:
            return db.execute('UPDATE filters SET name=?,criteria=? WHERE id=? AND user_id=?',(name,json.dumps(criteria,ensure_ascii=False),fid,uid)).rowcount>0
    def set_filter_enabled(self,uid,fid,enabled):
        with self.connect() as db: return db.execute('UPDATE filters SET enabled=? WHERE id=? AND user_id=?',(int(enabled),fid,uid)).rowcount>0
    def delete_filter(self,uid,fid):
        with self.connect() as db: return db.execute('DELETE FROM filters WHERE id=? AND user_id=?',(fid,uid)).rowcount>0
    def remember_item(self,key,item):
        with self.connect() as db:
            cur=db.execute('INSERT OR IGNORE INTO seen_items(item_key,item_json) VALUES (?,?)',(key,json.dumps(item,ensure_ascii=False,default=str))); return cur.rowcount==1
    def record_price(self,key,item):
        try: price=float(item.get('price')) if item.get('price') is not None else None
        except (TypeError,ValueError): price=None
        with self.connect() as db: db.execute('INSERT INTO observations(item_key,price,currency) VALUES (?,?,?)',(key,price,item.get('currency')))
    def analytics(self):
        with self.connect() as db:
            total=db.execute('SELECT COUNT(*) FROM seen_items').fetchone()[0]
            priced=db.execute('SELECT COUNT(*) FROM observations WHERE price IS NOT NULL').fetchone()[0]
            rows=db.execute('SELECT currency,COUNT(*),MIN(price),AVG(price),MAX(price) FROM observations WHERE price IS NOT NULL GROUP BY currency').fetchall()
            return total,priced,rows
