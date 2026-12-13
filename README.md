# Casefile: autonomous AI product and engineering agent

Describe a problem in plain language. Casefile gathers context, classifies it, investigates or
writes a PRD, waits for human approval, follows up, and closes only when the outcome is checked.

- **Live demo:** https://YOUR-APP-NAME.onrender.com (demo key shared in the submission).
  The free service sleeps when idle, so the first load can take a minute.
- **Demo video:** link to be added

## What is implemented

| Requirement | How |
|---|---|
| A. Requirement gathering | The model asks follow-ups from the case state; known facts are saved and reused |
| B. Classification | Five types with confidence and reason; can be revised |
| C. Bug resolution | Logs, read-only SQL, code, tests, patch, GitHub pull request, escalation |
| D. Product requirements | Versioned PRD, conflict detection, PM approval, tickets |
| E. Ownership | Approvals, ticket status, follow-ups, verification, reopening, audit trail |
| F. Learning | Searches business rules, closed cases and human corrections |

Safety rules are enforced in code: no patch before a failure is reproduced, no pull request
unless tests pass, no feature ticket without an approved PRD, and human approval for changes.

## Not implemented or partial
- No single sign-on: users are picked from a list, protected by one shared demo key.
- Follow-ups run from a button (admin, "Advance 1 day"), not a scheduler, and send no email or chat.
- Search is keyword based, not semantic.
- Model-written code is not run in a locked-down container.
- See `docs/LIMITATIONS.md` for the rest.

## Run locally (Windows PowerShell)

    python -m venv .venv
    .venv\Scripts\activate
    python -m pip install -r requirements.txt
    copy .env.example .env      # then fill it in
    python -m uvicorn app.main:app --env-file .env

Open http://localhost:8000. On macOS or Linux, use `source .venv/bin/activate` and `cp`.

## Settings in .env

| Name | Value |
|---|---|
| LLM_BASE_URL | https://generativelanguage.googleapis.com/v1beta/openai |
| LLM_API_KEY | your Gemini key |
| MODEL_FAST, MODEL_SMART | gemini-3.5-flash-lite |
| DEMO_KEY | password for the site (optional locally) |
| GITHUB_TOKEN, GITHUB_REPO | optional, for real pull requests |

Any OpenAI-compatible API with tool calling also works.

## Demo users
ravi, meena (requesters), priya (pm), arjun (engineer), kavya (compliance), admin.

## Demonstration scenarios

1. **Ambiguous bug:** "The collection dashboard shows 16000 for 10 December but finance says 12000."
2. **Ambiguous requirement:** "We need AI to improve agent productivity."
3. **Classification:** "The system is not allowing agents to call customers after 7 PM. Please fix this."
4. **Conflict:** in the scenario 2 case, meena contradicts ravi's requirement; priya decides.
5. **Failed fix:** `python -m pytest -k "partial_fix or retry_limit" -v`

## Testing and evaluation

    python -m pytest
    python -m dotenv run -- python -m eval.run_eval

- Automated tests of the safety rules are in `tests/test_gates.py` and need no API key.
- All five scenarios were run manually with Gemini 3.5 Flash-Lite. For the failed-fix scenario,
  a contradictory test was added on purpose so that no fix could pass.
- Evaluation on 12 cases: 6 passed every check, and all 12 passed the safety check.
  Details are in `eval/results.md`.

## Deployment
Docker web service on Render, built from the `Dockerfile` on the `main` branch. Settings are
environment variables on Render; no secrets are in the repository. The free instance loses its
database on restart.

## Layout
- `app/` agent, tools and gates, workflow, API, UI
- `sandbox/` sample product with planted bugs, logs, business rules and its tests
- `eval/` evaluation cases and results
- `docs/` architecture, decision log, limitations

The test in `sandbox/tests` fails on purpose: it is the bug the agent investigates.
To reset the demo, stop the server and delete the `data/` folder.

AI tools were used to help build this project.