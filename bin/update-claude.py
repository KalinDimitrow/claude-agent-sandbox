#!/usr/bin/env python3
"""Update the Claude Code CLI and Claude Desktop versions baked into the
sandbox image. Run on the host, in the sandbox copy you start the sandbox from.

  update-claude.py              CLI to the current stable release, Desktop to the
                                newest release, then rebuild if either changed
  update-claude.py --latest     the same, with the CLI's latest channel
  update-claude.py --cli-only   leave Desktop as it is
  update-claude.py 2.1.340      pin that exact CLI version (Desktop unchanged)
  update-claude.py --check      only show pinned and available versions

The versions live in .env as CLAUDE_VERSION and CLAUDE_DESKTOP_VERSION; Desktop
is skipped when CLAUDE_DESKTOP_VERSION is not in .env. Rebuilding goes through
bin/rebuild.sh, which stops the sandbox, rebuilds the changed modules, and
starts it again. The running Claude session ends; start a new one with
bin/claude-box.sh.

Standard library only, Python 3.10+.
"""
import argparse
import platform
import re
import subprocess
import sys
import urllib.request

from sandbox_env import ENV_FILE, ROOT, read_env

CLI_RELEASES = "https://downloads.claude.ai/claude-code-releases"
DESKTOP_PACKAGES = ("https://downloads.claude.ai/claude-desktop/apt/stable/dists/stable/main/"
                    "binary-{arch}/Packages")
VERSION = re.compile(r"^\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$")


def fetch(url: str) -> str:
    with urllib.request.urlopen(url, timeout=20) as response:
        return response.read().decode()


def cli_version(channel: str) -> str:
    version = fetch(f"{CLI_RELEASES}/{channel}").strip()
    if not VERSION.match(version):
        raise RuntimeError(f"unexpected answer for the {channel} channel: {version[:80]!r}")
    return version


def desktop_version() -> str:
    arch = {"x86_64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine())
    if not arch:
        raise RuntimeError(f"no Claude Desktop packages for {platform.machine()}")
    versions = []
    package = None
    for line in fetch(DESKTOP_PACKAGES.format(arch=arch)).splitlines():
        if line.startswith("Package: "):
            package = line.split(": ", 1)[1]
        elif line.startswith("Version: ") and package == "claude-desktop":
            versions.append(line.split(": ", 1)[1])
    if not versions:
        raise RuntimeError("no claude-desktop package in the repository index")
    return max(versions, key=lambda v: [int(n) for n in re.findall(r"\d+", v)])


def pin(key: str, version: str) -> None:
    text = ENV_FILE.read_text()
    line = f"{key}={version}"
    if re.search(rf"^{key}=.*$", text, flags=re.M):
        text = re.sub(rf"^{key}=.*$", line, text, flags=re.M)
    else:
        text = text.rstrip("\n") + f"\n{line}\n"
    ENV_FILE.write_text(text)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("version", nargs="?", help="exact CLI version, e.g. 2.1.340")
    target.add_argument("--latest", action="store_true", help="CLI from the latest channel instead of stable")
    target.add_argument("--check", action="store_true", help="show versions, change nothing")
    parser.add_argument("--cli-only", action="store_true", help="leave Claude Desktop as it is")
    args = parser.parse_args()

    env = read_env()
    with_desktop = "CLAUDE_DESKTOP_VERSION" in env and not args.cli_only and not args.version
    try:
        if args.check:
            print(f"CLI      pinned: {env.get('CLAUDE_VERSION') or '(not set)'}   "
                  f"stable: {cli_version('stable')}   latest: {cli_version('latest')}")
            if "CLAUDE_DESKTOP_VERSION" in env:
                print(f"Desktop  pinned: {env['CLAUDE_DESKTOP_VERSION'] or '(not set)'}   "
                      f"newest: {desktop_version()}")
            return 0
        if args.version and not VERSION.match(args.version):
            print(f"error: '{args.version}' is not a version like 2.1.340", file=sys.stderr)
            return 1
        wanted = {"CLAUDE_VERSION": args.version or cli_version("latest" if args.latest else "stable")}
        if with_desktop:
            wanted["CLAUDE_DESKTOP_VERSION"] = desktop_version()
    except (OSError, RuntimeError) as e:
        print(f"error: could not look up a version: {e}", file=sys.stderr)
        return 1

    changes = {k: v for k, v in wanted.items() if env.get(k) != v}
    if not changes:
        print("Already pinned to the wanted versions; nothing to do.")
        return 0
    for key, version in changes.items():
        print(f"{key}: {env.get(key) or '(not set)'} -> {version}", flush=True)
        pin(key, version)
    result = subprocess.run([str(ROOT / "bin/rebuild.sh")], cwd=ROOT)
    if result.returncode != 0:
        undo = " ".join(f"{k}={env.get(k, '')}" for k in changes)
        print(f"error: rebuild.sh failed; .env has the new versions. To undo, set {undo} back by hand.",
              file=sys.stderr)
        return result.returncode
    print("\nDone. Start a new session with bin/claude-box.sh (or --desktop).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
