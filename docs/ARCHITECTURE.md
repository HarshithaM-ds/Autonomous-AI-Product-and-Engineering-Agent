# Architecture

    Browser -> FastAPI (main.py) -> agent.py <-> LLM API
                     |                 |
                workflow.py        tools.py (gates) -> workspace.py -> per-case sandbox copy -> GitHub PR
                     |                 |
                     +---- SQLite: cases, evidence, approvals, requirements, audit, knowledge

## Core idea
The model proposes; code decides. Gates in `tools.py`:

| Action | Precondition |
|---|---|
| propose_patch | classified as bug, failure reproduced, only under app/, retry limit not reached |
| open_pull_request | patch exists, evidence cited, tests pass at that moment |
| release a fix | engineer approves, diff unchanged since review |
| config change | within the compliance limit, compliance approves |
| create_ticket | PRD approved by a pm |
| overwrite a requirement | never automatic; a pm resolves the conflict |
| close a case | requester confirms and, for bugs, the live tests pass |

## Context and memory
Each case keeps structured state (facts, unknowns, hypotheses, requirements) sent with every
model call, plus the last six user turns. Long-term knowledge is SQLite full-text search over
business documents, closed cases and human corrections, each with source and date.

## Cost and latency
A cheaper model handles intake; a stronger one is used once a case is a bug. Each call records
tokens, cost and milliseconds (`GET /api/metrics`). Limits: 12 tool rounds per message,
200k tokens per case.
