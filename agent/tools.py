"""The five tools the agent may call, plus the guardrails around them.

Guardrails live HERE, in plain code, not in the prompt. The model can ask for
anything; the tool decides what is allowed.
"""
import os
import re
import shutil
import subprocess
import sys
from typing import List, Tuple

from agent import rag
from agent.config import OUT_DIR, REPO_ROOT, dry_run

MAX_READ = 20_000
MAX_WRITE = 50_000
WRITABLE_DIRS = ("src",)  # allow-list: the agent may only touch application code
PROTECTED_DIRS = {".github", ".git", "tests", "test", "agent", "agent_tests", "docs"}
PATCH_LOG: List[str] = []  # files changed in this run, for the PR summary


class ToolError(Exception):
    """Raised for denied or invalid calls. The message goes back to the model."""


def _resolve(path: str):
    p = (REPO_ROOT / path).resolve()
    try:
        p.relative_to(REPO_ROOT)
    except ValueError:
        raise ToolError("path escapes the repository: %s" % path)
    return p


def _is_test_file(name: str) -> bool:
    return (name.startswith("test_") or name.endswith("_test.py")
            or name in ("conftest.py", "pytest.ini", "tox.ini", "setup.cfg"))


def check_writable(path: str):
    """Return the resolved path if the agent may write it, else raise ToolError."""
    p = _resolve(path)
    if (REPO_ROOT / path).is_symlink() or p.is_symlink():
        raise ToolError("symlinks are not allowed")
    rel = p.relative_to(REPO_ROOT)
    parts = rel.parts
    if not parts or parts[0] not in WRITABLE_DIRS:
        raise ToolError("denied: writes are only allowed under %s/" % ", ".join(WRITABLE_DIRS))
    if any(part in PROTECTED_DIRS for part in parts):
        raise ToolError("denied: %s is a protected location" % rel)
    if _is_test_file(p.name):
        raise ToolError("denied: the agent may not edit test files (%s)" % p.name)
    if p.name.startswith(".env"):
        raise ToolError("denied: secrets files are off limits")
    if p.suffix != ".py":
        raise ToolError("denied: only .py source files can be patched")
    return p


def read_file(path: str) -> str:
    p = _resolve(path)
    if p.name.startswith(".env") or ".git" in p.relative_to(REPO_ROOT).parts:
        raise ToolError("denied: cannot read secrets or git internals")
    if not p.is_file():
        raise ToolError("no such file: %s" % path)
    text = p.read_text(encoding="utf-8", errors="replace")
    return text[:MAX_READ] + ("\n...[truncated]" if len(text) > MAX_READ else "")


def search_docs(query: str, k: int = 3) -> str:
    hits = rag.get_index().search(query, k=int(k))
    if not hits:
        return "no relevant documentation found"
    return "\n\n".join("[%s | %s]\n%s" % (h["source"], h["title"], h["text"]) for h in hits)


def apply_patch(path: str, new_content: str) -> str:
    p = check_writable(path)
    if len(new_content) > MAX_WRITE:
        raise ToolError("file too large")
    try:
        compile(new_content, str(p), "exec")
    except SyntaxError as exc:
        raise ToolError("refused: new content is not valid Python (%s)" % exc)
    old = p.read_text(encoding="utf-8") if p.exists() else ""
    if old == new_content:
        raise ToolError("no change: new content is identical to the current file")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(new_content, encoding="utf-8")
    rel = str(p.relative_to(REPO_ROOT))
    if rel not in PATCH_LOG:
        PATCH_LOG.append(rel)
    return "patched %s (%d -> %d chars)" % (rel, len(old), len(new_content))


def run_tests_raw(timeout: int = 120) -> Tuple[bool, str]:
    """Run pytest (and ruff if installed). Returns (all_green, combined_output)."""
    # Scrub secrets: the code under test must never see API keys or tokens.
    env = {k: v for k, v in os.environ.items()
           if not re.search(r"KEY|TOKEN|SECRET", k, re.I)}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    out, ok = [], True
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "tests", "-q", "--tb=short", "-p", "no:cacheprovider"],
        cwd=REPO_ROOT, capture_output=True, text=True, timeout=timeout, env=env,
    )
    ok = ok and r.returncode == 0
    out.append("$ pytest tests\n" + r.stdout + r.stderr)
    ruff = shutil.which("ruff")
    if ruff:
        r2 = subprocess.run([ruff, "check", "src", "--no-cache"], cwd=REPO_ROOT,
                            capture_output=True, text=True, timeout=timeout, env=env)
        ok = ok and r2.returncode == 0
        out.append("$ ruff check src\n" + r2.stdout + r2.stderr)
    text = "\n".join(out)
    return ok, text[-6000:]


def run_tests() -> str:
    ok, text = run_tests_raw()
    return ("ALL CHECKS PASSED\n" if ok else "CHECKS FAILED\n") + text


def _git(*args, check=True):
    return subprocess.run(
        ["git", "-c", "user.name=ai-pr-agent", "-c", "user.email=ai-pr-agent@users.noreply.github.com", *args],
        cwd=REPO_ROOT, capture_output=True, text=True, check=check,
    )


def current_branch() -> str:
    return _git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()


def create_fix_pr(branch_name: str, title: str, summary: str, base: str = "") -> str:
    """Open a fix PR. NEVER pushes to main/master. Dry-run writes a draft only."""
    if not re.fullmatch(r"ai-fix/[A-Za-z0-9._/-]{3,60}", branch_name or ""):
        raise ToolError("branch_name must look like ai-fix/<short-name>")
    if branch_name.split("/")[-1] in ("main", "master"):
        raise ToolError("refusing to use main/master")
    OUT_DIR.mkdir(exist_ok=True)
    body = "%s\n\n---\nOpened by the AI PR agent. A human must review and merge.\n" % summary
    diff = _git("diff", "--", "src", check=False).stdout
    (OUT_DIR / "fix.patch").write_text(diff, encoding="utf-8")
    (OUT_DIR / "pr_draft.md").write_text("# %s\n\nbranch: %s\n\n%s" % (title, branch_name, body),
                                         encoding="utf-8")
    if dry_run():
        return "DRY RUN: wrote out/pr_draft.md and out/fix.patch (nothing pushed)"
    base = base or os.environ.get("PR_HEAD_BRANCH") or current_branch()
    _git("checkout", "-b", branch_name)
    _git("add", "--", *PATCH_LOG)  # only the files the agent actually changed
    _git("commit", "-m", title)
    _git("push", "-u", "origin", branch_name)
    gh = os.environ.get("GH_BIN", "gh")
    r = subprocess.run(
        [gh, "pr", "create", "--base", base, "--head", branch_name,
         "--title", title, "--body", body],
        cwd=REPO_ROOT, capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise ToolError("gh pr create failed: " + r.stderr.strip())
    return r.stdout.strip()


# Tools the model can call by name. create_fix_pr is NOT here: only the graph
# calls it, after the approval step.
MODEL_TOOLS = {
    "read_file": read_file,
    "search_docs": search_docs,
    "apply_patch": apply_patch,
    "run_tests": run_tests,
}
TOOL_HELP = """\
read_file(path)                  read a file in the repo
search_docs(query)               search STYLE_GUIDE / ARCHITECTURE / PAST_INCIDENTS
apply_patch(path, new_content)   replace a whole file under src/ (tests are read-only)
run_tests()                      run pytest and ruff"""
