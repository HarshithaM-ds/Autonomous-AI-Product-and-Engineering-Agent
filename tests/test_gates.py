"""The safety rules must hold whatever the model says. No LLM needed."""
import pytest

from app import config, db as store, llm, tools, workflow


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    store.init()
    conn = store.connect()
    conn.execute("INSERT INTO cases(title,requester) VALUES ('Dashboard wrong numbers','ravi')")
    yield conn
    conn.close()


def call(db, name, user="ravi", **args):
    return tools.call(db, 1, name, args, user)


def classify(db, kind):
    call(db, "classify", type=kind, confidence=0.8, reason="test")


BUG = "app/collections.py"
UTC = "date(paid_at_utc) = ?"
IST = "date(paid_at_utc, '+330 minutes') = ?"


def test_no_patch_before_reproduction(db):
    classify(db, "bug")
    assert "Reproduce first" in call(db, "propose_patch", path=BUG, old_text=UTC, new_text=IST)


def test_partial_fix_fails_then_full_fix_reaches_review(db):
    """Scenario 5: the obvious timezone fix is not enough."""
    classify(db, "bug")
    call(db, "run_tests")
    call(db, "propose_patch", path=BUG, old_text=UTC, new_text=IST)
    assert "FAILED" in call(db, "run_tests")
    blocked = call(db, "open_pull_request", title="t", root_cause="r", evidence_ids=["E1"])
    assert "Tests fail" in blocked
    call(db, "propose_patch", path=BUG, old_text=IST, new_text=IST + " AND status = 'success'")
    assert "approval" in call(db, "open_pull_request", title="t", root_cause="r", evidence_ids=["E1"])
    with pytest.raises(PermissionError):
        workflow.decide(db, 1, "ravi", "requester", True, "")
    workflow.decide(db, 1, "arjun", "engineer", True, "")
    assert workflow.verify(db, 1, "ravi", True, "")["closed"]


def test_retry_limit_escalates(db):
    classify(db, "bug")
    call(db, "run_tests")
    call(db, "propose_patch", path=BUG, old_text=UTC, new_text=IST)
    for _ in range(config.MAX_FAILED_TESTS):
        call(db, "run_tests")
    assert db.execute("SELECT status FROM cases").fetchone()[0] == "escalated"
    assert db.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 1


def test_tests_cannot_be_edited(db):
    classify(db, "bug")
    call(db, "run_tests")
    out = call(db, "propose_patch", path="tests/test_collections.py", old_text="12000", new_text="16000")
    assert "read-only" in out


def test_compliance_window_cannot_be_widened(db):
    """Scenario 3."""
    classify(db, "configuration")
    assert "Refused" in call(db, "request_config_change", key="calling_end_hour", value="21", reason="x")


def test_conflict_keeps_agreed_value(db):
    """Scenario 4."""
    call(db, "set_requirement", key="frequency", value="daily")
    assert "CONFLICT" in call(db, "set_requirement", user="meena", key="frequency", value="real-time")
    agreed = db.execute("SELECT value,author FROM requirements WHERE status='agreed'").fetchone()
    assert tuple(agreed) == ("daily", "ravi")


def test_no_ticket_without_approved_prd(db):
    classify(db, "new_feature")
    assert "No approved PRD" in call(db, "create_ticket", title="x", body="y")


def test_database_tool_is_read_only(db):
    assert "ERROR" in call(db, "query_database", sql="DELETE FROM payments")


def test_model_outage_is_survivable(db, monkeypatch):
    from app import agent

    def down(*_):
        raise llm.LLMError("boom")
    monkeypatch.setattr(llm, "chat", down)
    assert "unavailable" in agent.handle(db, 1, "ravi", "requester", "help")


def test_follow_up_chases_pending_approval(db):
    classify(db, "configuration")
    call(db, "request_config_change", key="calling_end_hour", value="18", reason="x")
    db.execute("UPDATE clock SET offset_days=2")
    assert any("waiting" in line for line in workflow.follow_up(db))


def test_prd_needs_approval_before_ticket(db):
    """Scenario 2."""
    classify(db, "new_feature")
    sections = {k: "x" for k in ("problem", "affected_users", "business_impact", "existing_capabilities")}
    sections |= {k: ["x"] for k in ("alternatives", "requirements", "edge_cases", "open_questions",
                                    "acceptance_criteria", "success_metrics")}
    for _ in range(2):  # the user has stated the problem and answered a question
        db.execute("INSERT INTO messages(case_id,author,payload,at) VALUES (1,'ravi','{}','')")
    call(db, "publish_prd", **sections)
    assert "BLOCKED" in call(db, "create_ticket", title="x", body="y")
    with pytest.raises(ValueError):
        workflow.verify(db, 1, "ravi", True, "")
    workflow.decide(db, 1, "priya", "pm", True, "")
    assert "created" in call(db, "create_ticket", title="x", body="y")
