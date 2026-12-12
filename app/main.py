import json
import threading
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from . import agent, config, db as store, workflow

# One write at a time: simple and safe for a single-instance demo (see docs/LIMITATIONS.md).
LOCK = threading.Lock()


@asynccontextmanager
async def lifespan(_app):
    store.init()
    yield


app = FastAPI(title="Casefile", lifespan=lifespan)


def get_db():
    db = store.connect()
    try:
        yield db
    finally:
        db.close()


def current_user(x_user: str = Header(), x_demo_key: str = Header(""), db=Depends(get_db)):
    if config.DEMO_KEY and x_demo_key != config.DEMO_KEY:
        raise HTTPException(401, "Wrong demo key")
    row = db.execute("SELECT * FROM users WHERE name=?", (x_user,)).fetchone()
    if not row:
        raise HTTPException(401, "Unknown user")
    return dict(row)


@app.exception_handler(PermissionError)
def forbidden(_req, exc):
    return JSONResponse({"detail": str(exc)}, 403)


@app.exception_handler(ValueError)
def bad_request(_req, exc):
    return JSONResponse({"detail": str(exc)}, 400)


class Text(BaseModel):
    text: str


class Decision(BaseModel):
    approve: bool
    note: str = ""


class Ticket(BaseModel):
    status: str
    blocker: str = ""


def need_case(db, case_id):
    row = db.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
    if not row:
        raise HTTPException(404, "No such case")
    return dict(row)


@app.get("/")
def index():
    return FileResponse(config.ROOT / "app" / "static" / "index.html")


@app.get("/api/cases")
def list_cases(user=Depends(current_user), db=Depends(get_db)):
    return store.rows(db, "SELECT id,title,requester,status,type FROM cases ORDER BY id DESC")


@app.post("/api/cases")
def new_case(body: Text, user=Depends(current_user), db=Depends(get_db)):
    with LOCK:
        cur = db.execute("INSERT INTO cases(title,requester,updated_at) VALUES (?,?,?)",
                         (body.text[:120], user["name"], store.now(db)))
        reply = agent.handle(db, cur.lastrowid, user["name"], user["role"], body.text)
    return {"id": cur.lastrowid, "reply": reply}


@app.post("/api/cases/{case_id}/messages")
def message(case_id: int, body: Text, user=Depends(current_user), db=Depends(get_db)):
    need_case(db, case_id)
    with LOCK:
        return {"reply": agent.handle(db, case_id, user["name"], user["role"], body.text)}


@app.get("/api/cases/{case_id}")
def case_file(case_id: int, user=Depends(current_user), db=Depends(get_db)):
    case = need_case(db, case_id)
    for key in ("facts", "unknowns", "hypotheses"):
        case[key] = json.loads(case[key])
    chat = []
    for r in store.rows(db, "SELECT author,payload FROM messages WHERE case_id=? ORDER BY id", case_id):
        m = json.loads(r["payload"])
        if m["role"] != "tool" and m.get("content"):
            text = m["content"].split(": ", 1)[-1] if m["role"] == "user" else m["content"]
            chat.append({"author": r["author"], "text": text})
    out = {"case": case, "chat": chat}
    # Requesters see progress; only staff see code, logs and query results.
    tables = ["approvals", "requirements", "prds", "tickets", "audit"]
    if user["role"] != "requester":
        tables += ["evidence", "test_runs"]
    for t in tables:
        out[t] = store.rows(db, f"SELECT * FROM {t} WHERE case_id=? ORDER BY id", case_id)
    if user["role"] == "requester":
        out["audit"] = [a for a in out["audit"] if not a["action"].startswith("tool:")]
        for a in out["approvals"]:
            a["detail"] = ""
        for t in out["tickets"]:
            t["body"] = ""
    return out


@app.post("/api/approvals/{approval_id}")
def approval(approval_id: int, body: Decision, user=Depends(current_user), db=Depends(get_db)):
    with LOCK:
        workflow.decide(db, approval_id, user["name"], user["role"], body.approve, body.note)
    return {"ok": True}


@app.post("/api/cases/{case_id}/conflicts/{requirement_id}")
def conflict(case_id: int, requirement_id: int, body: Decision,
             user=Depends(current_user), db=Depends(get_db)):
    with LOCK:
        workflow.resolve_conflict(db, case_id, requirement_id, user["name"], user["role"], body.approve)
    return {"ok": True}


@app.post("/api/cases/{case_id}/verify")
def verify(case_id: int, body: Decision, user=Depends(current_user), db=Depends(get_db)):
    need_case(db, case_id)
    with LOCK:
        return workflow.verify(db, case_id, user["name"], body.approve, body.note)


@app.post("/api/cases/{case_id}/feedback")
def feedback(case_id: int, body: Text, user=Depends(current_user), db=Depends(get_db)):
    need_case(db, case_id)
    if user["role"] == "requester":
        raise PermissionError("Only staff corrections are stored as knowledge.")
    with LOCK:
        workflow.feedback(db, case_id, user["name"], body.text)
    return {"ok": True}


@app.post("/api/tickets/{ticket_id}")
def ticket(ticket_id: int, body: Ticket, user=Depends(current_user), db=Depends(get_db)):
    if user["role"] not in ("engineer", "admin"):
        raise PermissionError("Only engineers update tickets.")
    if body.status not in ("open", "in_progress", "blocked", "done"):
        raise ValueError("Bad status")
    row = db.execute("SELECT case_id FROM tickets WHERE id=?", (ticket_id,)).fetchone()
    if not row:
        raise HTTPException(404, "No such ticket")
    with LOCK:
        db.execute("UPDATE tickets SET status=?,blocker=? WHERE id=?", (body.status, body.blocker, ticket_id))
        store.log(db, row[0], user["name"], f"ticket:{body.status}", body.blocker)
        if body.status == "done":
            db.execute("UPDATE cases SET status='verifying',updated_at=? WHERE id=?", (store.now(db), row[0]))
    return {"ok": True}


@app.post("/api/advance-day")
def advance_day(user=Depends(current_user), db=Depends(get_db)):
    if user["role"] != "admin":
        raise PermissionError("Admin only")
    with LOCK:
        db.execute("UPDATE clock SET offset_days=offset_days+1")
        return {"follow_ups": workflow.follow_up(db)}


@app.get("/api/metrics")
def metrics(user=Depends(current_user), db=Depends(get_db)):
    return store.rows(db, "SELECT case_id, COUNT(*) AS model_calls, SUM(tokens) AS tokens, "
                          "ROUND(SUM(cost),4) AS cost, ROUND(AVG(ms)) AS avg_ms "
                          "FROM audit WHERE action='model_call' GROUP BY case_id")
