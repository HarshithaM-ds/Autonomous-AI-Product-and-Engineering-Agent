"""Human decisions, follow-ups, verification and feedback. No model involved."""
import json
import sqlite3
import subprocess
import sys
from datetime import datetime

from . import config, db as store, tools, workspace


def decide(db, approval_id: int, user: str, role: str, approve: bool, note: str):
    a = db.execute("SELECT * FROM approvals WHERE id=? AND status='pending'", (approval_id,)).fetchone()
    if not a:
        raise ValueError("No pending approval with that id.")
    if role not in (a["role"], "admin"):
        raise PermissionError(f"Only the {a['role']} role may decide this.")
    case, detail = a["case_id"], json.loads(a["detail"])
    db.execute("UPDATE approvals SET status=?,decided_by=?,note=? WHERE id=?",
               ("approved" if approve else "rejected", user, note, approval_id))
    store.log(db, case, user, f"{a['kind']}:{'approved' if approve else 'rejected'}", note)
    status = "investigating"
    if approve and a["kind"] == "pull_request":
        if workspace.diff(case) != detail["diff"]:
            raise ValueError("The patch changed after review was requested. Ask for a new PR.")
        workspace.deploy(case)
        status = "verifying"
    elif approve and a["kind"] == "config_change":
        live = sqlite3.connect(config.DATA / "live" / "sandbox.db")
        live.execute("UPDATE config SET value=? WHERE key=?", (detail["value"], detail["key"]))
        live.commit()
        live.close()
        status = "verifying"
    elif approve and a["kind"] == "prd":
        status = "approved"
    tools.update(db, case, status=status)


def resolve_conflict(db, case_id: int, requirement_id: int, user: str, role: str, accept: bool):
    if role not in ("pm", "admin"):
        raise PermissionError("Only a product manager may resolve conflicts.")
    r = db.execute("SELECT * FROM requirements WHERE id=? AND case_id=? AND status='conflict'",
                   (requirement_id, case_id)).fetchone()
    if not r:
        raise ValueError("No open conflict with that id.")
    if accept:
        db.execute("UPDATE requirements SET status='superseded' WHERE case_id=? AND key=? AND status='agreed'",
                   (case_id, r["key"]))
    db.execute("UPDATE requirements SET status=? WHERE id=?", ("agreed" if accept else "rejected", requirement_id))
    store.log(db, case_id, user, "conflict_resolved", {"key": r["key"], "value": r["value"], "accepted": accept})
    tools.update(db, case_id, status="investigating")


def verify(db, case_id: int, user: str, solved: bool, note: str):
    """Closes only if the requester agrees AND, for bugs, the live check passes."""
    case = db.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
    if user != case["requester"]:
        raise PermissionError("Only the original requester can confirm the outcome.")
    waiting = db.execute("SELECT 1 FROM approvals WHERE case_id=? AND status='pending' UNION ALL "
                         "SELECT 1 FROM tickets WHERE case_id=? AND status!='done' UNION ALL "
                         "SELECT 1 FROM requirements WHERE case_id=? AND status='conflict'", (case_id,) * 3).fetchone()
    delivered = case["type"] not in ("bug", "new_feature", "enhancement") or case["status"] == "verifying"
    if solved and (waiting or not delivered):
        raise ValueError("Nothing has been delivered yet, or work is still open.")
    checked = True
    if case["type"] == "bug":
        p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"],
                           cwd=config.DATA / "live", capture_output=True, text=True, timeout=60)
        checked = p.returncode == 0
    if solved and checked:
        tools.update(db, case_id, status="closed")
        c = db.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
        db.execute("INSERT INTO knowledge VALUES (?,?,?,?,?)",
                   (c["title"], f"Type {c['type']}. Facts {c['facts']}. Findings {c['hypotheses']}. {note}",
                    "resolved_case", f"case {case_id}", store.now(db)))
    else:
        tools.update(db, case_id, status="reopened")
    store.log(db, case_id, user, "verification", {"solved": solved, "live_check": checked, "note": note})
    return {"closed": solved and checked, "live_check": checked}


def feedback(db, case_id: int, user: str, correction: str):
    """Human corrections become dated, attributed knowledge that later searches return."""
    title = db.execute("SELECT title FROM cases WHERE id=?", (case_id,)).fetchone()[0]
    db.execute("INSERT INTO knowledge VALUES (?,?,?,?,?)",
               (title, correction, "human_correction", user, store.now(db)))
    store.log(db, case_id, user, "feedback", correction)


def follow_up(db) -> list[str]:
    """Chases anything that has waited a day or more. Run it from cron or the demo button."""
    today = datetime.fromisoformat(store.now(db))
    sent = []

    def stale(at):
        return (today - datetime.fromisoformat(at)).days >= 1

    def send(case_id, text):
        store.log(db, case_id, "agent", "follow_up", text)
        sent.append(f"case {case_id}: {text}")

    for a in store.rows(db, "SELECT * FROM approvals WHERE status='pending'"):
        if stale(a["at"]):
            send(a["case_id"], f"@{a['role']}: {a['kind']} approval is still waiting.")
    for t in store.rows(db, "SELECT * FROM tickets WHERE status!='done'"):
        if stale(t["at"]):
            why = f" Blocked by: {t['blocker']}." if t["blocker"] else ""
            send(t["case_id"], f"@{t['assignee']}: ticket T{t['id']} is {t['status']}.{why}")
    for c in store.rows(db, "SELECT * FROM cases WHERE status IN ('gathering','verifying','conflict')"):
        if c["updated_at"] and stale(c["updated_at"]):
            ask = {"gathering": f"@{c['requester']}: I still need: {c['unknowns']}",
                   "verifying": f"@{c['requester']}: please confirm whether the problem is solved.",
                   "conflict": "@pm: two requirements conflict and need your decision."}[c["status"]]
            send(c["id"], ask)
    return sent
