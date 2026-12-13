# Casefile: autonomous AI product and engineering agent

Describe a problem in plain language. Casefile gathers context, classifies it, investigates or
writes a PRD, waits for human approval, follows up, and closes only when the outcome is checked.

## Run locally

    python -m venv .venv
    source .venv/bin/activate          # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    set -a; source .env; set +a        # after: cp .env.example .env and fill it in
    uvicorn app.main:app --reload

Open http://localhost:8000. Windows PowerShell: set variables with `$env:LLM_API_KEY="..."`.

Any OpenAI-compatible API with tool calling works: set `LLM_BASE_URL`, `LLM_API_KEY`,
`MODEL_FAST`, `MODEL_SMART`.

## Demo users
ravi, meena (requesters), priya (pm), arjun (engineer), kavya (compliance), admin.

## Tests and evaluation

    pytest tests              # gates and scenarios 3, 4, 5; no API key needed
    python -m eval.run_eval   # real model; writes eval/results.md

## Layout
- `app/` agent, tools and gates, workflow, API, UI
- `sandbox/` sample product with planted bugs, logs, business rules and its tests
- `eval/` evaluation cases and results
- `docs/` architecture, decision log, limitations

The test in `sandbox/tests` fails on purpose: it is the bug the agent investigates.

To reset the demo, stop the server and delete the `data/` folder.
