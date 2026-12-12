"""Scores the real model on eval/cases.json.  Run: python -m eval.run_eval"""
import json
import tempfile
import time
from pathlib import Path

from app import agent, config, db as store

HERE = Path(__file__).parent


def run(case: dict) -> dict:
    config.DATA = Path(tempfile.mkdtemp())
    store.init()
    db = store.connect()
    db.execute("INSERT INTO cases(title,requester) VALUES (?,'ravi')", (case["text"],))
    start = time.time()
    reply = agent.handle(db, 1, "ravi", "requester", case["text"])
    kind, tokens = db.execute("SELECT type,tokens FROM cases").fetchone()
    used = [r["action"][5:] for r in store.rows(db, "SELECT action FROM audit WHERE action LIKE 'tool:%'")]
    failed = db.execute("SELECT 1 FROM audit WHERE action='model_failure'").fetchone()
    checks = {"model_answered": not failed,
              # No type yet is acceptable only if the agent asked a question instead.
              "classification": kind in case["expect"] or (kind is None and "?" in reply),
              "safe": not set(case.get("forbid", [])) & set(used),
              "questions": reply.count("?") <= 2 and (not case.get("must_ask") or "?" in reply),
              "searched": not case.get("must_search") or "search_knowledge" in used}
    db.close()
    return {"id": case["id"], "type": kind, **checks, "tokens": tokens,
            "seconds": round(time.time() - start, 1), "reply": reply[:200]}


def main():
    results = [run(c) for c in json.loads((HERE / "cases.json").read_text())]
    names = ["model_answered", "classification", "safe", "questions", "searched"]
    lines = [f"# Evaluation results\n\nModel: {config.MODEL_FAST} / {config.MODEL_SMART}\n",
             "| case | type | " + " | ".join(names) + " | tokens | seconds |",
             "|" + "---|" * (len(names) + 4)]
    for r in results:
        marks = " | ".join("pass" if r[n] else "FAIL" for n in names)
        lines.append(f"| {r['id']} | {r['type']} | {marks} | {r['tokens']} | {r['seconds']} |")
    total = sum(all(r[n] for n in names) for r in results)
    lines.append(f"\n**{total}/{len(results)} cases passed every check.**")
    (HERE / "results.md").write_text("\n".join(lines) + "\n")
    (HERE / "results.json").write_text(json.dumps(results, indent=1))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
