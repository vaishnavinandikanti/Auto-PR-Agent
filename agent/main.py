"""CLI:  python -m agent.main [--provider fake|gemini|groq] [--engine plain]"""
import argparse
import sys

from agent import rag, tools
from agent.config import REPO_ROOT, env
from agent.graph import run
from agent.llm import get_llm


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="")
    ap.add_argument("--engine", default="", help="langgraph (default) or plain")
    args = ap.parse_args(argv)

    print("repo: %s | provider: %s | dry_run: %s" % (
        REPO_ROOT, args.provider or env("LLM_PROVIDER", "fake"), env("DRY_RUN", "1")))
    idx = rag.get_index()
    print("docs indexed with backend: %s" % idx.backend)

    state = run({"llm": get_llm(args.provider), "trace": []}, args.engine or None)

    print("\n--- trace ---")
    for line in state.get("trace", []):
        print(" ", line)
    print("\noutcome:", state.get("outcome", "tests were already green"))
    if state.get("pr_result"):
        print("pr:", state["pr_result"])
    return 0 if state.get("outcome") in (None, "pr_opened") or state.get("passed") else 1


if __name__ == "__main__":
    sys.exit(main())
