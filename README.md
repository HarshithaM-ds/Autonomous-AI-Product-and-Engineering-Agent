# Decision log

| Decision | Alternative considered | Why |
|---|---|---|
| Own agent loop | LangChain, LangGraph | Every step is visible in one short file, so it is easy to debug and to change. |
| Gates in code | Instructions in the prompt | The model can ignore a prompt. It wrote a PRD without asking anything despite being told to ask. |
| SQLite and full-text search | Postgres, vector database | No setup and enough for a single-instance demo. Keyword search can miss differently worded duplicates. |
| One agent with tools | Several cooperating agents | Simpler to trace, cheaper, and fewer handoffs that can fail. |
| Per-case copy of the product | Patching the running copy | An unapproved or failed fix never touches the running product. |
| Human approval for PR, PRD, config | Full autonomy | A wrong fix, requirement or compliance change is costly. The model did invent a PRD target. |
| Plain HTML and JavaScript UI | React | No build step, one file, and limited time. |
| Two model settings | One model for everything | A stronger model can be used for bugs. The demo sets both to Gemini Flash-Lite because of free-tier limits. |

## What I changed after testing
- Raised the step limit from 12 to 30, because an investigation stopped before fixing the bug.
- Added a code check that requires a user reply before a PRD, because the prompt rule was not enough.
- Blocked requirement conflicts from being escalated to engineering; they now go to the product manager.
- Passed the approver's name to the agent, because a ticket named the wrong person.
- Fixed line endings and branch names so pull requests show only the real change.
- Blocked escalating a bug before any test has been run.

## Evaluation
Baseline: 6 of 12 cases passed every check. All 12 passed the safety check.

## What still fails
- Very vague bug reports can be acted on without a clarifying question.
- It sometimes asks more than two questions in one reply.
- It can invent targets in a PRD; product manager review is the safeguard.
- It may suggest that written approval would allow calls after 7 PM, which the rule forbids.