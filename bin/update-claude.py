#!/usr/bin/env python3
"""Update the Claude Code version baked into the sandbox image. Run on the
host, in the sandbox copy you start the sandbox from.

  update-claude.py              pin the current stable release in .env and rebuild
  update-claude.py 2.1.340      pin that exact version and rebuild
  update-claude.py --latest     pin the current latest release and rebuild
  update-claude.py --check      only show the pinned, stable and latest versions

The version lives in .env as CLAUDE_VERSION. Rebuilding goes through
bin/rebuild.sh, which stops the sandbox, rebuilds only the claude module and
the agent image (it is the last module), and starts the sandbox again. The
running Claude session ends; start a new one with bin/claude-box.sh.

Standard library only, Python 3.10+.
"""
import argparse
import re
import subprocess
import sys
import urllib.request

from sandbox_env import ENV_FILE, ROOT, read_env

RELEASES = "https://downloads.claude.ai/claude-code-releases"
VERSION = re.compile(r"^\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$")


def channel_version(channel: str) -> str:
    with urllib.request.urlopen(f"{RELEASES}/{channel}", timeout=20) as response:
        version = response.read().decode().strip()
    if not VERSION.match(version):
        raise RuntimeError(f"unexpected answer for the {channel} channel: {version[:80]!r}")
    return version


def pin_version(version: str) -> None:
    text = ENV_FILE.read_text()
    line = f"CLAUDE_VERSION={version}"
    if re.search(r"^CLAUDE_VERSION=.*$", text, flags=re.M):
        text = re.sub(r"^CLAUDE_VERSION=.*$", line, text, flags=re.M)
    else:
        text = text.rstrip("\n") + f"\n{line}\n"
    ENV_FILE.write_text(text)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("version", nargs="?", help="exact version, e.g. 2.1.340")
    target.add_argument("--latest", action="store_true", help="use the latest channel instead of stable")
    target.add_argument("--check", action="store_true", help="show versions, change nothing")
    args = parser.parse_args()

    pinned = read_env().get("CLAUDE_VERSION", "")
    try:
        if args.check:
            print(f"pinned in .env: {pinned or '(not set)'}")
            print(f"stable:         {channel_version('stable')}")
            print(f"latest:         {channel_version('latest')}")
            return 0
        if args.version:
            if not VERSION.match(args.version):
                print(f"error: '{args.version}' is not a version like 2.1.340", file=sys.stderr)
                return 1
            wanted = args.version
        else:
            wanted = channel_version("latest" if args.latest else "stable")
    except (OSError, RuntimeError) as e:
        print(f"error: could not look up the version: {e}", file=sys.stderr)
        return 1

    if wanted == pinned:
        print(f"Already pinned to {pinned}; nothing to do.")
        return 0
    print(f"CLAUDE_VERSION: {pinned or '(not set)'} -> {wanted}", flush=True)
    pin_version(wanted)
    result = subprocess.run([str(ROOT / "bin/rebuild.sh")], cwd=ROOT)
    if result.returncode != 0:
        print(f"error: rebuild.sh failed; .env now says {wanted}. Set CLAUDE_VERSION={pinned} "
              f"back by hand to undo.", file=sys.stderr)
        return result.returncode
    print("\nDone. Start a new session with bin/claude-box.sh.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
