# Known limitations

- Login is a user picker plus one shared demo key. Real deployment needs SSO.
- Model-written code runs in a subprocess without secrets in its environment, but it is not a
  real sandbox: it can reach the network and filesystem. Production needs a locked-down container.
- One global lock: requests are processed one at a time.
- "Release" copies the approved files into a local live copy; it does not deploy a service.
- Follow-ups are written to the audit trail, not sent by email or chat.
- Search is keyword-based, so differently worded duplicates can be missed.
- Conflicts are detected only when the model uses the same requirement key.
- Conflicting knowledge documents are returned with dates; there is no automatic precedence.
- One sample product with a small test suite; passing tests does not prove a fix is complete.
- On free hosting the database may be lost on restart.
- The model can invent targets in a PRD despite instructions. PM review is the safeguard; numbers are not checked in code.
- Engineering tickets are short and do not copy the PRD's acceptance criteria.
- On very vague bug reports ("the dashboard is not working") the agent can skip clarification and fix whatever fault it finds. Human PR review is the safeguard.
- It sometimes asks more than two questions in one reply.
