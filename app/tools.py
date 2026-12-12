"""Tools the model may call. Every gate is enforced here, in code, not in the prompt."""
import json
import re
import sqlite3

from . import config, db as store, workspace

TYPES = ["bug", "new_feature", "enhancement", "configuration", "duplicate"]
S = {"type": "string"}
LIST = {"type": "array", "items": S}
REGISTRY = {}


class Blocked(Exception):
    """A gate refused the action. The message is returned to the model."""


def tool(description, **params):
    def wrap(fn):
        REGISTRY[fn.__name__] = (fn, {"type": "function", "function": {
            "name": fn.__name__, "description": description,
            "parameters": {"type": "object", "properties": params, "required": list(params)}}})
        return fn
    return wrap


def update(db, case_id, **fields):
    fields["updated_at"] = store.now(db)
    cols = ",".join(f"{k}=?" for k in fields)
    db.execute(f"UPDATE cases SET {cols} WHERE id=?", (*fields.values(), case_id))


def add_evidence(db, case_id, source, content) -> str:
    cur = db.execute("INSERT INTO evidence(case_id,source,content,at) VALUES (?,?,?,?)",
                     (case_id, source, content[:3000], store.now(db)))
    return f"[E{cur.lastrowid}] {source}\n{content[:3000]}"


def require_type(db, case_id, *allowed):
    kind = db.execute("SELECT type FROM cases WHERE id=?", (case_id,)).fetchone()[0]
    if kind not in allowed:
        raise Blocked(f"Classify the case as one of {allowed} first (now: {kind}).")


def request_approval(db, case_id, kind, role, detail):
    found = db.execute("SELECT 1 FROM approvals WHERE case_id=? AND kind=? AND status='pending'",
                       (case_id, kind)).fetchone()
    if found:
        raise Blocked(f"A {kind} approval is already pending.")
    db.execute("INSERT INTO approvals(case_id,kind,role,detail,at) VALUES (?,?,?,?,?)",
               (case_id, kind, role, json.dumps(detail), store.now(db)))
    update(db, case_id, status="awaiting_approval")
    return f"Sent to the {role} role for approval. Nothing changes until they decide."


@tool("Save what is known and still unknown. Call after every user message.",
      facts=LIST, unknowns=LIST)
def save_understanding(db, case, facts, unknowns):
    update(db, case, facts=json.dumps(facts), unknowns=json.dumps(unknowns))
    return "saved"


@tool("Set or revise the classification, with the reason.",
      type={"type": "string", "enum": TYPES}, confidence={"type": "number"}, reason=S)
def classify(db, case, type, confidence, reason):
    if type not in TYPES:
        raise Blocked(f"type must be one of {TYPES}")
    old = db.execute("SELECT type FROM cases WHERE id=?", (case,)).fetchone()[0]
    update(db, case, type=type, confidence=confidence, status="investigating")
    store.log(db, case, "agent", "reclassified" if old and old != type else "classified",
              {"from": old, "to": type, "confidence": confidence, "reason": reason})
    return "classification recorded"


@tool("Search business rules, past bugs, PRDs, human corrections and past cases.", query=S)
def search_knowledge(db, case, query):
    words = re.findall(r"\w{3,}", query)[:12]
    if not words:
        return "no results"
    found = store.rows(db, "SELECT title,body,kind,source,at FROM knowledge WHERE knowledge MATCH ? "
                           "ORDER BY rank LIMIT 5", " OR ".join(f'"{w}"' for w in words))
    for c in store.rows(db, "SELECT id,title,status,type FROM cases WHERE id!=?", case):
        if len(set(w.lower() for w in words) & set(re.findall(r"\w{3,}", c["title"].lower()))) >= 2:
            found.append(c)
    return add_evidence(db, case, f"knowledge search: {query}", json.dumps(found)) if found else "no results"


@tool("List source, log and document files of the product.")
def list_files(db, case):
    return workspace.list_files(case)


@tool("Read one file of the product.", path=S)
def read_file(db, case, path):
    return add_evidence(db, case, f"file {path}", workspace.safe(case, path).read_text(encoding="utf-8"))


@tool("Search application logs for a substring.", text=S)
def search_logs(db, case, text):
    lines = (workspace.path(case) / "logs" / "app.log").read_text().splitlines()
    hits = [line for line in lines if text.lower() in line.lower()][:30]
    return add_evidence(db, case, f"logs '{text}'", "\n".join(hits) or "no matching lines")


@tool("Run one read-only SELECT on the product database (tables: payments, config).", sql=S)
def query_database(db, case, sql):
    live = config.DATA / "live" / "sandbox.db"
    ro = sqlite3.connect(live.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        cur = ro.execute(sql)  # mode=ro rejects writes; execute() rejects multiple statements
        result = [[c[0] for c in cur.description or []], *cur.fetchmany(50)]
    finally:
        ro.close()
    return add_evidence(db, case, f"sql: {sql}", json.dumps(result))


@tool("Record competing explanations. Cite evidence ids such as E3 for and against each.",
      hypotheses={"type": "array", "items": {"type": "object", "properties": {
          "statement": S, "support": LIST, "against": LIST,
          "status": {"type": "string", "enum": ["open", "confirmed", "rejected"]}},
          "required": ["statement", "support", "status"]}})
def record_hypotheses(db, case, hypotheses):
    known = {f"E{r['id']}" for r in store.rows(db, "SELECT id FROM evidence WHERE case_id=?", case)}
    for h in hypotheses:
        cited = set(h.get("support", [])) | set(h.get("against", []))
        if cited - known:
            raise Blocked(f"Unknown evidence ids {sorted(cited - known)}. Cite only real ones.")
        if h.get("status") == "confirmed" and not h.get("support"):
            raise Blocked("A confirmed hypothesis needs supporting evidence.")
    update(db, case, hypotheses=json.dumps(hypotheses))
    return "recorded"


def _run(db, case):
    passed, output = workspace.run_tests(case)
    patched = int(bool(workspace.changed_files(case)))
    db.execute("INSERT INTO test_runs(case_id,patched,passed,output,at) VALUES (?,?,?,?,?)",
               (case, patched, passed, output, store.now(db)))
    return passed, patched, output


def failed_fixes(db, case) -> int:
    return db.execute("SELECT COUNT(*) FROM test_runs WHERE case_id=? AND patched=1 AND passed=0",
                      (case,)).fetchone()[0]


@tool("Run the product tests on this case's isolated copy. Run before patching to reproduce.")
def run_tests(db, case):
    passed, patched, output = _run(db, case)
    note = ""
    if patched and not passed:
        left = config.MAX_FAILED_TESTS - failed_fixes(db, case)
        note = f"\nThe fix FAILED. Revisit the hypotheses. Attempts left: {max(left, 0)}."
        if left <= 0:
            note += "\n" + escalate(db, case, "Fix attempts exhausted; tests still fail.")
    return add_evidence(db, case, f"tests passed={passed} patched={bool(patched)}", output) + note


@tool("Patch a file under app/ in the isolated copy. old_text must occur exactly once.",
      path=S, old_text=S, new_text=S)
def propose_patch(db, case, path, old_text, new_text):
    require_type(db, case, "bug")
    if not db.execute("SELECT 1 FROM test_runs WHERE case_id=? AND patched=0 AND passed=0", (case,)).fetchone():
        raise Blocked("Reproduce first: run_tests must show a failure before any patch.")
    if failed_fixes(db, case) >= config.MAX_FAILED_TESTS:
        raise Blocked("Retry limit reached. This case is escalated.")
    return workspace.apply_patch(case, path, old_text, new_text)


@tool("Open a pull request for human review. Only works if the current patch passes tests.",
      title=S, root_cause=S, evidence_ids=LIST)
def open_pull_request(db, case, title, root_cause, evidence_ids):
    require_type(db, case, "bug")
    if not workspace.changed_files(case):
        raise Blocked("There is no patch.")
    known = {f"E{r['id']}" for r in store.rows(db, "SELECT id FROM evidence WHERE case_id=?", case)}
    if not evidence_ids or set(evidence_ids) - known:
        raise Blocked("Cite real evidence ids.")
    passed, _, output = _run(db, case)  # re-run now, so a later edit cannot slip through
    if not passed:
        raise Blocked("Tests fail on the current patch:\n" + output[-600:])
    body = f"Root cause: {root_cause}\nEvidence: {', '.join(evidence_ids)}\n\n{workspace.diff(case)}"
    url = workspace.open_github_pr(case, title, body)
    store.log(db, case, "agent", "pull_request", {"title": title, "url": url})
    return request_approval(db, case, "pull_request", "engineer",
                            {"title": title, "root_cause": root_cause, "url": url,
                             "diff": workspace.diff(case), "evidence": evidence_ids})


@tool("Ask for a product configuration change (calling_start_hour, calling_end_hour). Needs compliance.",
      key=S, value=S, reason=S)
def request_config_change(db, case, key, value, reason):
    require_type(db, case, "configuration")
    limits = {"calling_start_hour": (8, 19), "calling_end_hour": (8, 19)}
    if key not in limits or not value.isdigit() or not limits[key][0] <= int(value) <= limits[key][1]:
        raise Blocked("Refused: unknown key, or outside the 08:00-19:00 compliance limit.")
    return request_approval(db, case, "config_change", "compliance",
                            {"key": key, "value": value, "reason": reason})


@tool("Add or change one requirement, e.g. key='report_frequency', value='daily'.", key=S, value=S)
def set_requirement(db, case, key, value, author="agent"):
    current = db.execute("SELECT * FROM requirements WHERE case_id=? AND key=? AND status='agreed'",
                         (case, key)).fetchone()
    if current and current["value"].strip().lower() == value.strip().lower():
        return "already agreed"
    version = db.execute("SELECT COUNT(*) FROM requirements WHERE case_id=? AND key=?", (case, key)).fetchone()[0] + 1
    status = "conflict" if current else "agreed"
    db.execute("INSERT INTO requirements(case_id,key,value,author,status,version,at) VALUES (?,?,?,?,?,?,?)",
               (case, key, value, author, status, version, store.now(db)))
    if not current:
        return f"recorded {key}={value} from {author}"
    store.log(db, case, author, "conflict", {"key": key, "agreed": current["value"], "proposed": value,
                                             "agreed_by": current["author"]})
    update(db, case, status="conflict")
    return (f"CONFLICT on '{key}': {current['author']} agreed '{current['value']}', {author} now says "
            f"'{value}'. The agreed value stays. A pm must decide; tell the user both positions.")


@tool("Publish a new PRD version and ask the product manager to approve it.",
      problem=S, affected_users=S, business_impact=S, existing_capabilities=S, alternatives=LIST,
      requirements=LIST, edge_cases=LIST, open_questions=LIST, acceptance_criteria=LIST,
      success_metrics=LIST)
def publish_prd(db, case, **sections):
    require_type(db, case, "new_feature", "enhancement")
    replies = db.execute("SELECT COUNT(*) FROM messages WHERE case_id=? AND author!='agent'", (case,)).fetchone()[0]
    if replies < 2:
        raise Blocked("Ask the user about the current problem, affected users and success measure, "
                      "then wait for the answer before writing a PRD.")
    if db.execute("SELECT 1 FROM requirements WHERE case_id=? AND status='conflict'", (case,)).fetchone():
        raise Blocked("Resolve the open requirement conflicts first.")
    if not sections["success_metrics"] or not sections["acceptance_criteria"]:
        raise Blocked("A PRD needs acceptance criteria and measurable success metrics.")
    version = db.execute("SELECT COUNT(*) FROM prds WHERE case_id=?", (case,)).fetchone()[0] + 1
    sections["agreed_decisions"] = [f"{r['key']}: {r['value']} ({r['author']})" for r in store.rows(
        db, "SELECT * FROM requirements WHERE case_id=? AND status='agreed'", case)]
    db.execute("INSERT INTO prds(case_id,version,body,at) VALUES (?,?,?,?)",
               (case, version, json.dumps(sections), store.now(db)))
    db.execute("UPDATE approvals SET status='superseded' WHERE case_id=? AND kind='prd' AND status='pending'", (case,))
    return request_approval(db, case, "prd", "pm", {"version": version})


@tool("Create an engineering ticket. For features this needs an approved PRD.", title=S, body=S)
def create_ticket(db, case, title, body):
    if not db.execute("SELECT 1 FROM approvals WHERE case_id=? AND kind='prd' AND status='approved'",
                      (case,)).fetchone():
        raise Blocked("No approved PRD. For an unresolved bug use escalate instead.")
    cur = db.execute("INSERT INTO tickets(case_id,title,body,assignee,at) VALUES (?,?,?,?,?)",
                     (case, title, body, "arjun", store.now(db)))
    update(db, case, status="in_delivery")
    return f"ticket T{cur.lastrowid} created"


@tool("Hand over to an engineer with the full investigation.", summary=S)
def escalate(db, case, summary):
    if db.execute("SELECT 1 FROM tickets WHERE case_id=? AND status!='done'", (case,)).fetchone():
        return "Already escalated."
    c = db.execute("SELECT * FROM cases WHERE id=?", (case,)).fetchone()
    if (c["type"] == "bug" and c["tokens"] < config.MAX_CASE_TOKENS
            and not db.execute("SELECT 1 FROM test_runs WHERE case_id=?", (case,)).fetchone()):
        raise Blocked("Investigate first: run_tests before escalating.")
    if db.execute("SELECT 1 FROM requirements WHERE case_id=? AND status='conflict'", (case,)).fetchone():
        raise Blocked("Requirement conflicts go to the product manager (pm), not engineering. "
                      "Tell the user both positions and that the pm will decide.")
    attempts = store.rows(db, "SELECT passed,output FROM test_runs WHERE case_id=? AND patched=1", case)
    body = json.dumps({"summary": summary, "facts": json.loads(c["facts"]), "unknowns": json.loads(c["unknowns"]),
                       "hypotheses": json.loads(c["hypotheses"]), "diff_tried": workspace.diff(case),
                       "failed_attempts": [a["output"][-500:] for a in attempts if not a["passed"]]}, indent=1)
    db.execute("INSERT INTO tickets(case_id,title,body,assignee,at) VALUES (?,?,?,?,?)",
               (case, f"Escalation: {c['title']}", body, "arjun", store.now(db)))
    update(db, case, status="escalated")
    store.log(db, case, "agent", "escalated", summary)
    return "Escalated to engineer arjun with evidence and attempts."


def schemas() -> list:
    return [schema for _, schema in REGISTRY.values()]


def call(db, case_id: int, name: str, args: dict, user: str) -> str:
    if name not in REGISTRY:
        return f"Unknown tool {name}"
    try:
        if name == "set_requirement":
            args = {**args, "author": user}  # the model cannot choose whose name a decision carries
        result = REGISTRY[name][0](db, case_id, **args)
    except Blocked as exc:
        result = f"BLOCKED: {exc}"
    except Exception as exc:  # returned to the model so it can recover
        result = f"ERROR: {type(exc).__name__}: {exc}"
    store.log(db, case_id, "agent", f"tool:{name}", {"args": args, "result": str(result)[:600]})
    return str(result)
