#!/usr/bin/env python3
"""Set up the sandbox on a new PC, and give the agent new projects. Run on the
host, in the sandbox copy you start the sandbox from (not one in WORKTREES).

  bootstrap.py                  check .env and tools, fetch the global skill
                                submodules, link them, and list the projects.
                                Also warns when a project's rust-toolchain.toml
                                pins a toolchain RUST_TOOLCHAINS does not bake in
  bootstrap.py add <project>    make PROJECT_DIR/<project> available to the agent:
                                a worktree WORKTREES/<project> on AGENT_BRANCH,
                                with its submodules
      --name NAME               name the worktree folder NAME instead
  --dry-run                     print the commands without running them

Never runs git inside an existing worktree in WORKTREES: the agent can edit
those, including their submodules' git config. Git runs only in your own
repos, and in a worktree right after creating it. Building and starting stay
with rebuild.sh and claude-box.sh.

Standard library only, Python 3.11+ (tomllib).
"""
import argparse
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

from sandbox_env import BRANCH_PREFIX, ROOT, read_env


class SetupError(Exception):
    pass


def run(*args: str | Path, cwd: Path, dry_run: bool) -> None:
    print("$ " + " ".join(str(a) for a in args) + f"    (in {cwd})", flush=True)
    if not dry_run:
        subprocess.run([str(a) for a in args], cwd=cwd, check=True)


def git_out(*args: str, cwd: Path) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ""


def load_settings() -> tuple[Path, Path, str]:
    env = read_env()
    problems, warnings = [], []

    paths = {}
    for key in ("PROJECT_DIR", "WORKTREES"):
        path = Path(env.get(key, ""))
        if not path.is_absolute() or not path.is_dir():
            problems.append(f"{key} in .env must be an existing absolute path (got '{path}')")
        paths[key] = path.resolve()
    if not problems and ROOT.is_relative_to(paths["WORKTREES"]):
        problems.append(f"this sandbox copy ({ROOT}) is inside WORKTREES: the agent could edit "
                        f"its own proxy allowlist and rules. Run it from a copy outside WORKTREES.")

    branch = env.get("AGENT_BRANCH", "")
    if not branch.startswith(f"{BRANCH_PREFIX}/"):
        problems.append(f"AGENT_BRANCH in .env must start with '{BRANCH_PREFIX}/' (got '{branch}'); "
                        f"the agent can only commit there")

    if env.get("HOST_UID", "1000") != str(os.getuid()):
        problems.append(f"HOST_UID in .env is {env.get('HOST_UID', '1000')}, but `id -u` is {os.getuid()}")
    if not env.get("GIT_USER_NAME") or not env.get("GIT_USER_EMAIL"):
        warnings.append("GIT_USER_NAME / GIT_USER_EMAIL are not set in .env; commits in the sandbox will fail")
    for tool in ("podman", "podman-compose", "git-lfs"):
        if not shutil.which(tool):
            warnings.append(f"{tool} not found on this host")

    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    if problems:
        raise SetupError("\n".join(problems))
    return paths["PROJECT_DIR"], paths["WORKTREES"], branch


# Installed with every toolchain by rustup's default profile.
DEFAULT_COMPONENTS = {"rustc", "cargo", "rust-std", "rust-docs", "rustfmt", "clippy"}


def baked_toolchains(value: str) -> dict[str, set[str]]:
    baked = {}
    for spec in value.split():
        name, *components = spec.split("+")
        baked[name] = set(components)
    return baked


def toolchain_warnings(projects: Path) -> list[str]:
    baked = baked_toolchains(read_env().get("RUST_TOOLCHAINS", ""))
    warnings = []
    for pin in sorted(projects.glob("*/rust-toolchain.toml")):
        project = pin.parent.name
        try:
            toolchain = tomllib.loads(pin.read_text()).get("toolchain", {})
        except tomllib.TOMLDecodeError as e:
            warnings.append(f"{project}: rust-toolchain.toml is not valid TOML ({e})")
            continue
        channel = toolchain.get("channel")
        if not channel or channel == "stable":
            continue
        if channel not in baked:
            warnings.append(f"{project} pins {channel}, which RUST_TOOLCHAINS in .env does not "
                            f"include; cargo will fail in the sandbox. Add it, then bin/rebuild.sh")
            continue
        missing = set(toolchain.get("components", [])) - DEFAULT_COMPONENTS - baked[channel]
        if missing:
            warnings.append(f"{project} needs {', '.join(sorted(missing))} for {channel}; add "
                            f"'+{'+'.join(sorted(missing))}' to it in RUST_TOOLCHAINS, then bin/rebuild.sh")
    return warnings


def setup_sandbox(dry_run: bool) -> None:
    if (ROOT / ".gitmodules").is_file():
        run("git", "submodule", "update", "--init", cwd=ROOT, dry_run=dry_run)
    run(sys.executable, ROOT / "bin/skills.py", "--home", ROOT / "agent-home", cwd=ROOT, dry_run=dry_run)


def agent_worktrees(git_dir: Path, worktrees: Path) -> list[tuple[Path, Path]]:
    found = []
    for gitdir_file in sorted(git_dir.glob("worktrees/*/gitdir")):
        wt_git = Path(gitdir_file.read_text().strip())
        if wt_git.is_relative_to(worktrees):
            found.append((gitdir_file.parent, wt_git.parent))
    return found


def submodule_state(repo: Path) -> str:
    if not (repo / ".gitmodules").is_file():
        return "none"
    listed = git_out("config", "-f", ".gitmodules", "--get-regexp", r"\.path$", cwd=repo)
    registered = git_out("config", "--get-regexp", r"^submodule\..*\.url$", cwd=repo)
    total, done = len(listed.splitlines()), len(registered.splitlines())
    return "ok" if done >= total else f"{done}/{total} init"


def show_status(projects: Path, worktrees: Path) -> None:
    rows = [("project", "worktree", "branch", "submodules", "manifest")]
    for git_dir in sorted(projects.glob("*/.git")):
        if not git_dir.is_dir():
            continue
        repo = git_dir.parent
        found = agent_worktrees(git_dir, worktrees)
        if not found:
            rows.append((repo.name, "-", "-", "-", "-"))
        for admin, wt in found:
            head = (admin / "HEAD").read_text().strip().removeprefix("ref: refs/heads/")
            manifest = "yes" if (wt / ".claude/skills-manifest.txt").is_file() else "no"
            rows.append((repo.name, str(wt.relative_to(worktrees)), head,
                         submodule_state(repo), manifest))
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    print()
    for r in rows:
        print("  ".join(cell.ljust(w) for cell, w in zip(r, widths)).rstrip())


def add_project(projects: Path, worktrees: Path, branch: str, project: str,
                name: str | None, dry_run: bool) -> None:
    repo = (projects / project).resolve()
    if repo.parent != projects or not (repo / ".git").is_dir():
        raise SetupError(f"'{project}' must be a repo folder directly inside PROJECT_DIR ({projects}); "
                         f"the git mounts only find repos there")
    wt = worktrees / (name or repo.name)

    if wt.exists():
        if any(w == wt for _, w in agent_worktrees(repo / ".git", worktrees)):
            print(f"{wt} is already a worktree of {repo}; nothing to do.")
            return
        raise SetupError(f"{wt} already exists and is not a worktree of {repo}")

    if git_out("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", cwd=repo):
        run("git", "worktree", "add", wt, branch, cwd=repo, dry_run=dry_run)
    else:
        run("git", "worktree", "add", "-b", branch, wt, cwd=repo, dry_run=dry_run)

    if (repo / ".gitmodules").is_file():
        # Writes the shared .git/config, which only the host can do.
        run("git", "submodule", "init", cwd=repo, dry_run=dry_run)
        # The worktree was created just now, so nothing in it comes from the agent yet.
        run("git", "submodule", "update", cwd=wt, dry_run=dry_run)

    print(f"\nDone. Restart the sandbox (bin/stop.sh && bin/claude-box.sh) so the git "
          f"mounts include {repo.name}.")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="print the commands only")
    sub = parser.add_subparsers(dest="command")
    add = sub.add_parser("add", help="give the agent a worktree of PROJECT_DIR/<project>")
    add.add_argument("project", help="repo folder name inside PROJECT_DIR")
    add.add_argument("--name", help="worktree folder name in WORKTREES (default: the repo's)")
    add.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS,
                     help="print the commands only")
    args = parser.parse_args()

    try:
        projects, worktrees, branch = load_settings()
        for w in toolchain_warnings(projects):
            print(f"warning: {w}", file=sys.stderr)
        if args.command == "add":
            add_project(projects, worktrees, branch, args.project, args.name, args.dry_run)
        else:
            setup_sandbox(args.dry_run)
        show_status(projects, worktrees)
    except SetupError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as e:
        print(f"error: command failed ({e.returncode}): {' '.join(map(str, e.cmd))}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
