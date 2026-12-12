import json
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, role TEXT);
CREATE TABLE IF NOT EXISTS cases(
  id INTEGER PRIMARY KEY, title TEXT, requester TEXT, status TEXT DEFAULT 'gathering',
  type TEXT, confidence REAL, facts TEXT DEFAULT '[]', unknowns TEXT DEFAULT '[]',
  hypotheses TEXT DEFAULT '[]', tokens INTEGER DEFAULT 0, updated_at TEXT);
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, case_id INTEGER, author TEXT, payload TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS evidence(id INTEGER PRIMARY KEY, case_id INTEGER, source TEXT, content TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS test_runs(id INTEGER PRIMARY KEY, case_id INTEGER, patched INTEGER, passed INTEGER, output TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS approvals(id INTEGER PRIMARY KEY, case_id INTEGER, kind TEXT, role TEXT, detail TEXT,
  status TEXT DEFAULT 'pending', decided_by TEXT, note TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS requirements(id INTEGER PRIMARY KEY, case_id INTEGER, key TEXT, value TEXT,
  author TEXT, status TEXT, version INTEGER, at TEXT);
CREATE TABLE IF NOT EXISTS prds(id INTEGER PRIMARY KEY, case_id INTEGER, version INTEGER, body TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY, case_id INTEGER, title TEXT, body TEXT,
  status TEXT DEFAULT 'open', assignee TEXT, blocker TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, case_id INTEGER, actor TEXT, action TEXT, detail TEXT,
  tokens INTEGER DEFAULT 0, cost REAL DEFAULT 0, ms INTEGER DEFAULT 0, at TEXT);
CREATE TABLE IF NOT EXISTS clock(offset_days INTEGER);
CREATE VIRTUAL TABLE IF NOT EXISTS knowledge USING fts5(title, body, kind, source, at);
"""

USERS = [("ravi", "requester"), ("meena", "requester"), ("priya", "pm"),
         ("arjun", "engineer"), ("kavya", "compliance"), ("admin", "admin")]


def connect() -> sqlite3.Connection:
    config.DATA.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(config.DATA / "app.db", timeout=30, isolation_level=None)
    db.row_factory = sqlite3.Row
    return db


def now(db) -> str:
    days = db.execute("SELECT offset_days FROM clock").fetchone()[0]
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat(timespec="seconds")


def rows(db, sql, *args) -> list[dict]:
    return [dict(r) for r in db.execute(sql, args)]


def log(db, case_id, actor, action, detail="", tokens=0, cost=0.0, ms=0):
    if not isinstance(detail, str):
        detail = json.dumps(detail)
    db.execute("INSERT INTO audit(case_id,actor,action,detail,tokens,cost,ms,at) VALUES (?,?,?,?,?,?,?,?)",
               (case_id, actor, action, detail[:4000], tokens, cost, ms, now(db)))


def init(reset: bool = False):
    """Creates tables, seeds users and knowledge, and builds the 'live' sandbox copy."""
    if reset and config.DATA.exists():
        shutil.rmtree(config.DATA)
    db = connect()
    db.executescript(SCHEMA)
    if not db.execute("SELECT 1 FROM clock").fetchone():
        db.execute("INSERT INTO clock VALUES (0)")
    db.executemany("INSERT OR IGNORE INTO users VALUES (?,?)", USERS)
    if not db.execute("SELECT 1 FROM knowledge").fetchone():
        text = (config.SANDBOX / "docs" / "business_rules.md").read_text(encoding="utf-8")
        for block in text.split("## ")[1:]:
            title, body = block.split("\n", 1)
            db.execute("INSERT INTO knowledge VALUES (?,?,?,?,?)",
                       (title, body.strip(), "document", "business_rules.md", now(db)))
    live = config.DATA / "live"
    if not live.exists():
        shutil.copytree(config.SANDBOX, live, ignore=shutil.ignore_patterns("__pycache__", "*.db"))
        subprocess.run([sys.executable, "seed.py", "sandbox.db"], cwd=live, check=True)
    db.close()
