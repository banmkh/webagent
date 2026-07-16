---
type: concept
tags: [abstain, answer, canonical]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/retrieve.py", "src/copilot/nodes/manager.py"]
---

# ABSTAIN_ANSWER

Both abstain layers and the manager's exhausted-loop abstain emit the same canonical `ABSTAIN_ANSWER` text, under status `answered`. The client always sees a normal answered turn whose body is the polite "I don't have that information" message — never an error and never a special status.

↩ Hub: [[wiki/concepts/abstain-and-critic]]
