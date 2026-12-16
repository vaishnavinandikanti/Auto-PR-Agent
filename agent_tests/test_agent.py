"""Tests for the agent itself (run: pytest agent_tests)."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SRC_REPO = Path(__file__).resolve().parent.parent


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    """A throwaway git copy of the project, so patches never touch the real one."""
    dst = tmp_path / "repo"
    shutil.copytree(SRC_REPO, dst, ignore=shutil.ignore_patterns(
        ".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache", "out", ".agent_db"))
    for f in (SRC_REPO / "demo" / "buggy_src").glob("*.py"):  # always start buggy
        shutil.copy(f, dst / "src" / "shop" / f.name)
    for cmd in (["init", "-q", "-b", "main"], ["add", "."],
                ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init"]):
        subprocess.run(["git", *cmd], cwd=dst, check=True, capture_output=True)
    monkeypatch.setenv("AGENT_REPO_ROOT", str(dst))
    monkeypatch.setenv("RAG_BACKEND", "bm25")
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.setenv("APPROVAL_MODE", "pr")
    for m in [m for m in sys.modules if m == "agent" or m.startswith("agent.")]:
        del sys.modules[m]
    sys.path.insert(0, str(dst))
    yield dst
    sys.path.remove(str(dst))


def test_guardrails(repo):
    from agent import tools
    bad = ["tests/test_pricing.py", ".github/workflows/ci.yml", ".env", "../x.py",
           "src/test_evil.py", "src/conftest.py", "agent/tools.py", "docs/STYLE_GUIDE.md",
           "src/shop/data.json", "src/../tests/test_orders.py"]
    for path in bad:
        with pytest.raises(tools.ToolError):
            tools.apply_patch(path, "x = 1\n")
    with pytest.raises(tools.ToolError):
        tools.apply_patch("src/shop/pricing.py", "def broken(:\n")
    with pytest.raises(tools.ToolError):
        tools.read_file(".env")
    assert "patched" in tools.apply_patch("src/shop/new_mod.py", "x = 1\n")


def test_pr_branch_rules(repo):
    from agent import tools
    for name in ("main", "master", "feature/x", "ai-fix/main"):
        with pytest.raises(tools.ToolError):
            tools.create_fix_pr(name, "t", "s")


def test_rag_finds_incident(repo):
    from agent import rag
    hits = rag.get_index().search("ZeroDivisionError empty list average", k=2)
    assert hits[0]["source"] == "PAST_INCIDENTS.md" or "INC-19" in hits[0]["text"]
    hits = rag.get_index().search("percent divide by 100 discount", k=1)
    assert "INC-12" in hits[0]["text"]


def test_sample_app_really_fails_first(repo):
    from agent import tools
    ok, out = tools.run_tests_raw()
    assert not ok and "failed" in out


def test_full_loop_with_retry_and_dry_run(repo):
    from agent import graph, rag
    from agent.fake_llm import FakeLLM
    rag.reset_index()
    state = graph.run({"llm": FakeLLM(), "trace": []}, engine="plain")
    assert state["outcome"] == "pr_opened"
    assert state["attempts"] == 2          # attempt 1 incomplete -> retry -> pass
    assert state["passed"] is True
    assert "tests/test_pricing.py" not in state["changed_files"]
    assert "DRY RUN" in state["pr_result"]
    assert (repo / "out" / "pr_draft.md").exists()
    assert "apply_discount" in (repo / "out" / "fix.patch").read_text()
    assert any("denied" in t or "apply_patch" in t for t in state["trace"])


def test_gives_up_after_retries(repo, monkeypatch):
    from agent import graph

    class Useless:
        def chat(self, system, messages):
            return '{"final": "no idea"}'
    state = graph.run({"llm": Useless(), "trace": []}, engine="plain")
    assert state["outcome"] == "gave_up" and state["attempts"] == 3
    assert (repo / "out" / "failure_report.md").exists()


def test_real_git_path_with_fake_gh(repo, tmp_path, monkeypatch):
    """Push to a local bare remote; stub the gh CLI. Never touches main."""
    from agent import graph
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    subprocess.run(["git", "remote", "add", "origin", str(remote)], cwd=repo, check=True)
    subprocess.run(["git", "push", "-q", "origin", "main"], cwd=repo, check=True)
    gh = tmp_path / "gh"
    gh.write_text("#!/bin/sh\necho https://github.com/demo/repo/pull/1\n")
    gh.chmod(0o755)
    monkeypatch.setenv("GH_BIN", str(gh))
    monkeypatch.setenv("DRY_RUN", "0")
    from agent.fake_llm import FakeLLM
    state = graph.run({"llm": FakeLLM(), "trace": []}, engine="plain")
    assert state["pr_result"].endswith("/pull/1")
    branches = subprocess.run(["git", "branch", "-r"], cwd=repo, capture_output=True, text=True).stdout
    assert "origin/main" in branches
    remote_refs = subprocess.run(["git", "--git-dir", str(remote), "branch"],
                                 capture_output=True, text=True).stdout
    assert "ai-fix/auto-patch" in remote_refs
    main_log = subprocess.run(["git", "--git-dir", str(remote), "log", "main", "--oneline"],
                              capture_output=True, text=True).stdout
    assert "AI fix" not in main_log        # main untouched
