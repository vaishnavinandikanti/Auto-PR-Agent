# 3-minute interview demo

1. (20s) Problem: "CI goes red, a developer loses 20 minutes finding a one-line bug. I built an agent that proposes the fix as a PR."
2. (20s) Show `docs/` and `src/`: two real bugs, and project rules in docs.
3. (30s) `pytest tests -q` -> 5 failures.
4. (60s) `python -m agent.main`. Narrate the trace: baseline red -> diagnose uses search_docs (finds INC-12/INC-19) -> patch -> **guardrail refused a test edit** -> verify FAIL -> retry -> verify PASS -> approval prompt -> PR draft.
5. (30s) Show `git diff` and `out/pr_draft.md`. Say: "a human merges it, the agent can't."
6. (20s) Show `agent/tools.py::check_writable`. "Safety is code, not a prompt."

Likely questions: why JSON actions instead of native tool calling (provider-agnostic, works on free tiers); why BM25 fallback (no downloads, fine for a few docs); how would you evaluate it (a set of seeded bugs, measure fix rate, attempts, cost); what if the fix is wrong but tests pass (human review, add tests, never auto-merge).
