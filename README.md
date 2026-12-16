# Auto-PR Code Reviewer & Bug Fixer (free, LangGraph)

When CI fails on a pull request, an agent investigates, reads the project rules
(RAG), patches the code, re-runs the tests (up to 3 tries) and opens a **fix PR**
for a human to review. It never pushes to `main` and can never edit tests.

```
baseline -> diagnose -> patch -> verify --pass--> approval -> create_pr -> END
                          ^        |                 |
                          +--fail--+ (max 3)         +--no--> declined
                                   +--still failing--> report_failure
```

## Folder structure
```
agent/        config.py  rag.py  tools.py  graph.py  llm.py  fake_llm.py  main.py
agent_tests/  tests for the agent itself (guardrails, RAG, full loop, git path)
src/shop/     sample app with 2 intentional bugs (pricing.py, orders.py)
demo/         buggy_src/ = pristine copy for resetting, DEMO_SCRIPT.md
tests/        the app's tests (these FAIL on purpose until the agent fixes src/)
docs/         STYLE_GUIDE.md  ARCHITECTURE.md  PAST_INCIDENTS.md   <- RAG corpus
.github/workflows/  ci.yml  ai-pr-agent.yml
```

## 1. Run locally (no API key, no internet beyond pip)
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # or: pip install langgraph python-dotenv pytest ruff
cp .env.example .env                     # defaults: fake LLM, DRY_RUN=1

pytest tests -q                          # see the 2 bugs fail (3 failures)
python -m agent.main                     # run the agent (answer y at the prompt)
pytest tests -q                          # now green
git diff                                 # inspect the fix
cat out/pr_draft.md                      # the PR it would open
cp demo/buggy_src/*.py src/shop/ && rm -rf out   # reset to run the demo again
```
The `fake` provider replays a script. It is for the offline demo only. Its first
patch is deliberately incomplete so you can watch the **retry loop**, and it also
tries to edit a test file so you can watch the **guardrail** refuse.

Test the agent itself: `pytest agent_tests -q`

## 2. Use a real free LLM
1. Get a key: Gemini at https://aistudio.google.com/apikey or Groq at https://console.groq.com/keys (both have free tiers; limits change).
2. In `.env`: `LLM_PROVIDER=gemini` + `GEMINI_API_KEY=...` (or `groq` + `GROQ_API_KEY=...`).
3. Reset (`cp demo/buggy_src/*.py src/shop/`) and run `python -m agent.main`
Optional: `RAG_BACKEND=chroma` (downloads a small embedding model on first run).

## 3. Trigger it live on GitHub
```bash
git init && git add . && git commit -m "init" && git branch -M main
gh repo create ai-pr-agent-demo --public --source=. --push     # use made-up code only
```
Then in the repo: **Settings > Secrets and variables > Actions > New secret**:
`GEMINI_API_KEY`. **Settings > Actions > General**: set Workflow permissions to
"Read and write" and tick "Allow GitHub Actions to create and approve pull requests".

Important: the sample app is buggy, so `main` itself is red. That is fine for a demo.
```bash
git checkout -b feature/discounts
echo "# touch" >> README.md && git commit -am "feature work" && git push -u origin feature/discounts
gh pr create --fill                       # CI runs and FAILS
# ~2 minutes later the AI PR Agent workflow runs and opens ai-fix/auto-patch
gh pr list                                # PR "AI fix: make CI green" targets feature/discounts
```
Review and merge the fix PR yourself. Also turn on branch protection for `main`.

## Safety design (say this in the interview)
- **Allow-list, not block-list:** `apply_patch` only writes `*.py` under `src/`. Tests, `conftest.py`, `.github/`, `.env`, docs, `agent/`, symlinks and `../` paths are refused in code, and the refusal is returned to the model as an observation.
- **Syntax gate:** patched code must compile before it is written.
- **Verification is real:** pass/fail comes from running pytest and ruff, not from the model's opinion.
- **Bounded:** 8 tool steps per stage, 3 patch attempts, then a failure report.
- **Human gate:** the agent only opens a PR (`ai-fix/*` branch, never main). `create_fix_pr` is not exposed to the model; only the graph calls it after approval.
- **Secrets:** pytest runs with all `*KEY*`, `*TOKEN*`, `*SECRET*` variables removed from its environment. CI runs the agent code from the default branch, not from the PR, skips forks, and skips its own `ai-fix/*` branches (no loops).

## Honest limits
- Only handles bugs fixable by editing Python under `src/`; sends whole files, so it suits small files.
- Prompt injection from repo content is reduced (allow-list, tests hidden from edits), not eliminated, so a human review of every PR is required.
- The free API tiers have rate limits; a failing run can use ~10-20 calls.
