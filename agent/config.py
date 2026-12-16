"""Settings. Everything comes from environment variables / .env."""
import os
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(
    os.environ.get("AGENT_REPO_ROOT", Path(__file__).resolve().parent.parent)
).resolve()
load_dotenv(REPO_ROOT / ".env")


def env(name, default=""):
    return os.environ.get(name, default)


def max_retries():
    return int(env("MAX_RETRIES", "3"))


def dry_run():
    return env("DRY_RUN", "1") == "1"


OUT_DIR = REPO_ROOT / "out"
