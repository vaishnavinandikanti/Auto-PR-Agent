"""LangGraph state machine:

  baseline -> diagnose -> patch -> verify --pass--> approval -> create_pr -> END
                            ^         |
                            +--fail---+  (up to MAX_RETRIES, then report_failure)

Nodes are plain functions (state -> partial state), so they can be unit-tested
and run with or without langgraph installed.
"""
import sys
from typing import Callable, Dict, List, Optional, TypedDict

from agent import tools
from agent.config import OUT_DIR, env, max_retries
from agent.llm import parse_json

STEP_LIMIT = 8
SYSTEM = """You are a careful senior engineer fixing a failing CI run.
Reply with EXACTLY ONE JSON object per turn, nothing else:
  {"tool": "<name>", "args": {...}}   to call a tool
  {"final": "<text>"}                 when you are done with this stage
Tools:
%s
Rules: follow docs/STYLE_GUIDE.md. Fix the code, NEVER the tests. Edit only files
under src/. When you patch a file, send its COMPLETE new content."""


class State(TypedDict, total=False):
    llm: object
    passed: bool
    test_output: str
    diagnosis: str
    attempts: int
    notes: List[str]
    changed_files: List[str]
    approved: bool
    pr_result: str
    outcome: str
    trace: List[str]


def tool_loop(llm, task: str, allowed: List[str], trace: List[str]) -> str:
    """Tiny ReAct loop: model picks a tool, we run it, feed the result back."""
    messages = [{"role": "user", "content": task}]
    help_text = "\n".join(l for l in tools.TOOL_HELP.splitlines()
                          if l.split("(")[0].strip() in allowed)
    system = SYSTEM % help_text
    for _ in range(STEP_LIMIT):
        raw = llm.chat(system, messages)
        action = parse_json(raw)
        messages.append({"role": "assistant", "content": raw})
        if not action:
            messages.append({"role": "user", "content": "Reply with one JSON object."})
            continue
        if "final" in action:
            return str(action["final"])
        name, args = action.get("tool"), action.get("args") or {}
        if name not in allowed:
            obs = "ERROR: tool %r is not available now. Allowed: %s" % (name, allowed)
        else:
            try:
                obs = tools.MODEL_TOOLS[name](**args)
            except tools.ToolError as exc:
                obs = "ERROR: %s" % exc
            except TypeError as exc:
                obs = "ERROR: bad arguments (%s)" % exc
        trace.append("%s(%s) -> %s" % (name, ", ".join(args), obs.splitlines()[0][:80]))
        messages.append({"role": "user", "content": "Tool result:\n%s" % obs[:4000]})
    return "(step limit reached)"


# ---- nodes -----------------------------------------------------------------
def baseline(state: State) -> Dict:
    ok, out = tools.run_tests_raw()
    return {"passed": ok, "test_output": out, "attempts": 0, "notes": [],
            "trace": ["baseline: %s" % ("green" if ok else "red")]}


def diagnose(state: State) -> Dict:
    trace = list(state.get("trace", []))
    task = ("CI is failing. Output:\n%s\n\nInvestigate: search the docs and read the "
            "relevant source files. Do NOT patch yet. Finish with a short root-cause "
            "diagnosis." % state["test_output"])
    text = tool_loop(state["llm"], task, ["read_file", "search_docs"], trace)
    return {"diagnosis": text, "trace": trace}


def patch(state: State) -> Dict:
    n = state.get("attempts", 0) + 1
    trace = list(state.get("trace", []))
    trace.append("patch attempt %d" % n)
    task = ("Diagnosis: %s\n\nCurrent failing output:\n%s\n\nPrevious attempts: %s\n\n"
            "Fix the bugs with apply_patch, then finish." % (
                state["diagnosis"], state["test_output"], state.get("notes") or "none"))
    text = tool_loop(state["llm"], task, ["read_file", "search_docs", "apply_patch"], trace)
    return {"attempts": n, "trace": trace, "changed_files": list(tools.PATCH_LOG),
            "notes": list(state.get("notes", [])) + ["attempt %d: %s" % (n, text)]}


def verify(state: State) -> Dict:
    ok, out = tools.run_tests_raw()
    trace = list(state.get("trace", []))
    trace.append("verify attempt %d: %s" % (state["attempts"], "PASS" if ok else "FAIL"))
    return {"passed": ok, "test_output": out, "trace": trace}


def report_failure(state: State) -> Dict:
    OUT_DIR.mkdir(exist_ok=True)
    body = "# Agent could not fix the failure\n\nAttempts: %d\n\nDiagnosis:\n%s\n\nLast output:\n%s\n" % (
        state["attempts"], state.get("diagnosis"), state["test_output"])
    (OUT_DIR / "failure_report.md").write_text(body, encoding="utf-8")
    return {"outcome": "gave_up", "approved": False}


def approval(state: State) -> Dict:
    mode = env("APPROVAL_MODE", "cli")
    if mode == "pr":  # CI: opening the PR is the gate, a human must merge it
        return {"approved": True}
    diff = tools._git("diff", "--", "src", check=False).stdout
    print("\n=== PROPOSED CHANGE ===\n%s\n=======================" % diff)
    if not sys.stdin.isatty():
        return {"approved": False}
    ans = input("Open a fix PR with this change? [y/N] ").strip().lower()
    return {"approved": ans == "y"}


def create_pr(state: State) -> Dict:
    files = ", ".join(state.get("changed_files", []))
    summary = ("## Root cause\n%s\n\n## Files changed\n%s\n\n## Verification\n"
               "pytest + ruff passed after %d attempt(s).\n\n## Attempts\n%s" % (
                   state.get("diagnosis"), files, state["attempts"],
                   "\n".join("- " + n for n in state.get("notes", []))))
    try:
        result = tools.create_fix_pr("ai-fix/auto-patch", "AI fix: make CI green", summary)
    except tools.ToolError as exc:
        return {"outcome": "pr_failed", "pr_result": str(exc)}
    return {"outcome": "pr_opened", "pr_result": result}


def declined(state: State) -> Dict:
    return {"outcome": "declined_by_human"}


# ---- routing ---------------------------------------------------------------
def after_baseline(s: State) -> str:
    return "done" if s["passed"] else "diagnose"


def after_verify(s: State) -> str:
    if s["passed"]:
        return "approval"
    return "patch" if s["attempts"] < max_retries() else "report_failure"


def after_approval(s: State) -> str:
    return "create_pr" if s.get("approved") else "declined"


NODES: Dict[str, Callable] = {
    "baseline": baseline, "diagnose": diagnose, "patch": patch, "verify": verify,
    "approval": approval, "create_pr": create_pr, "report_failure": report_failure,
    "declined": declined,
}
NEXT: Dict[str, Callable] = {
    "baseline": after_baseline,
    "diagnose": lambda s: "patch",
    "patch": lambda s: "verify",
    "verify": after_verify,
    "approval": after_approval,
    "create_pr": lambda s: "done",
    "report_failure": lambda s: "done",
    "declined": lambda s: "done",
}
TARGETS = {
    "baseline": ["diagnose", "done"], "diagnose": ["patch"], "patch": ["verify"],
    "verify": ["approval", "patch", "report_failure"],
    "approval": ["create_pr", "declined"], "create_pr": ["done"],
    "report_failure": ["done"], "declined": ["done"],
}


def build_graph():
    """Compile the LangGraph app."""
    from langgraph.graph import END, START, StateGraph

    g = StateGraph(State)
    for name, fn in NODES.items():
        g.add_node(name, fn)
    g.add_edge(START, "baseline")
    for name, targets in TARGETS.items():
        g.add_conditional_edges(
            name, NEXT[name], {t: (END if t == "done" else t) for t in targets})
    return g.compile()


def run_plain(state: State) -> State:
    """Same graph, executed by a 10-line loop. Used if langgraph is missing."""
    node = "baseline"
    while node != "done":
        state.update(NODES[node](state))
        node = NEXT[node](state)
    return state


def run(state: State, engine: Optional[str] = None) -> State:
    engine = engine or env("GRAPH_ENGINE", "langgraph")
    if engine == "langgraph":
        try:
            return build_graph().invoke(state, {"recursion_limit": 40})
        except ImportError:
            print("[graph] langgraph not installed, using plain runner")
    return run_plain(state)
