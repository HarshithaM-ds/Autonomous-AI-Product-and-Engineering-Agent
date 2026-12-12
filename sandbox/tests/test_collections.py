import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import seed  # noqa: E402
from app.collections import daily_total  # noqa: E402


def test_dashboard_matches_finance_ledger(tmp_path):
    path = tmp_path / "s.db"
    seed.build(str(path))
    db = sqlite3.connect(path)
    # Finance ledger figure for 10 Dec (IST business day).
    assert daily_total(db, "2026-12-10") == 12000
