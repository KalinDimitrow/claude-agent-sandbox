"""Shared by the bin/*.py scripts: the sandbox root, its .env, and the branch
prefix the git mounts make writable. Standard library only, Python 3.10+."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
BRANCH_PREFIX = "agent"


def read_env(path: Path = ENV_FILE) -> dict[str, str]:
    env = {}
    if path.is_file():
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip().strip("\"'")
    return env
