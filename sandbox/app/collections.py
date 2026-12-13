"""Collections dashboard of the sample product (deliberately imperfect)."""
import sqlite3


def daily_total(db: sqlite3.Connection, day: str) -> int:
    """Total collected on a business day (IST), in rupees."""
    row = db.execute(
        """
        SELECT COALESCE(SUM(amount), 0)
        FROM payments
        WHERE status = 'success'
          AND date(datetime(paid_at_utc, '+5 hours', '+30 minutes')) = ?
        """,
        (day,),
    ).fetchone()
    return row[0]
