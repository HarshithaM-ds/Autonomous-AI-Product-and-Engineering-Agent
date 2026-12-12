"""Builds the sample product database. Run: python seed.py [path]"""
import sqlite3
import sys

SCHEMA = """
DROP TABLE IF EXISTS payments;
DROP TABLE IF EXISTS config;
CREATE TABLE payments(id INTEGER PRIMARY KEY, account TEXT, amount INTEGER,
                      status TEXT, paid_at_utc TEXT);
CREATE TABLE config(key TEXT PRIMARY KEY, value TEXT);
"""

# Correct total for IST day 2026-12-10 is 12000 (ids 1, 2 and 3).
PAYMENTS = [
    (1, "A101", 5000, "success", "2026-12-09 20:00:00"),   # 01:30 IST on the 10th
    (2, "A102", 4000, "success", "2026-12-10 06:00:00"),
    (3, "A103", 3000, "success", "2026-12-10 12:00:00"),
    (4, "A104", 2000, "reversed", "2026-12-10 09:00:00"),  # bounced, must not count
    (5, "A105", 7000, "success", "2026-12-10 20:00:00"),   # 01:30 IST on the 11th
]

CONFIG = [("calling_start_hour", "8"), ("calling_end_hour", "19")]


def build(path: str = "sandbox.db") -> None:
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    db.executemany("INSERT INTO payments VALUES (?,?,?,?,?)", PAYMENTS)
    db.executemany("INSERT INTO config VALUES (?,?)", CONFIG)
    db.commit()
    db.close()


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "sandbox.db")
