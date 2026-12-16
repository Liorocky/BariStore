@AGENTS.md

## Delegation
You are the orchestrator: plan, decide, and integrate. Don't do bulk work yourself.

- Multi-file or long implementation -> `implementer`
- Searching, counting, listing, summarizing files or logs -> `Explore`
- Analysis or summaries that will drive a decision -> `analyst` (never Explore)
- After any non-trivial change -> `reviewer` (never review your own work)
- Keep for yourself: architecture decisions, ambiguous bugs, the final answer
- Trivial edits (a few lines): do them directly, delegating costs more than it saves
- Subagents can't see this conversation. Every brief must include: goal, file paths, constraints, definition of done
- Before acting on a subagent's claim that matters, spot-check the cited file and line yourself
