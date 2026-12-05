#!/bin/bash
# Bring the sandbox down, rebuild images only if the files that define them
# changed since the last rebuild, then bring it back up. Run this after
# editing a Dockerfile/docker-compose.yml/.env or the module list below,
# before bin/claude-box.sh.
#
#   rebuild.sh            rebuild only if tracked files changed
#   rebuild.sh --force    rebuild unconditionally (e.g. after an upstream base-image update)
set -euo pipefail
# Scripts live in bin/; work from the sandbox root (compose file, .env, modules/).
cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.."

# Image modules, built in this order, each on top of the previous one
# (modules/<path>.Dockerfile -> localhost/sandbox-<file name>, e.g.
# agents/claude -> localhost/sandbox-claude). Comment a line to drop a module;
# base must stay first and agents/claude last: modules/agents/agents.Dockerfile
# (built by docker-compose.yml) starts from localhost/sandbox-claude.
MODULES=(
  base
  tools
  rust
  desktop
  browser
  blender
  agents/claude-desktop
  agents/antigravity
  nodejs
  agents/claude
)

# Files baked into the images at build time. proxy/squid.conf and
# proxy/allowed-domains.txt are deliberately excluded: they're bind-mounted
# read-only at runtime (see docker-compose.yml), so edits to them take effect
# on the next `up` without needing a rebuild.
TRACKED_FILES=(modules/*.Dockerfile modules/*/*.Dockerfile proxy/Dockerfile docker-compose.yml bin/rebuild.sh)
# Tarballs fetched into downloads/ (see below) count too: a newer one rebuilds.
DOWNLOAD_GLOB="downloads/*.tar.gz"
# The .env values passed to the image builds. Other .env settings only apply
# at `up`, so changing them needs a restart, not a rebuild.
BUILD_ENV_KEYS=(HOST_UID AGENT_USER CLAUDE_VERSION ACP_VERSION RUST_TOOLCHAINS CLAUDE_DESKTOP_VERSION)
STATE_FILE=".last-build-state"

env_value() {
  local v
  v="$([ -f .env ] && grep -E "^$1=" .env | tail -1 | cut -d= -f2- || true)"
  v="${v%\"}"; v="${v#\"}"
  printf '%s' "$v"
}

state() {
  # git hash-object reads each file's current on-disk content, so uncommitted
  # edits count too, not just committed ones.
  {
    local downloads
    shopt -s nullglob; downloads=($DOWNLOAD_GLOB); shopt -u nullglob
    for f in "${TRACKED_FILES[@]}" ${downloads[@]+"${downloads[@]}"}; do
      git hash-object "$f"
    done
    for key in "${BUILD_ENV_KEYS[@]}"; do
      echo "$key=$(env_value "$key")"
    done
  } | sha256sum | cut -d' ' -f1
}

PROJECT="$(env_value COMPOSE_PROJECT_NAME)"
[ -n "$PROJECT" ] || { echo "Set COMPOSE_PROJECT_NAME in .env" >&2; exit 1; }
# Versions baked into the image have no defaults; fail before a long build.
for key in CLAUDE_VERSION ACP_VERSION; do
  [ -n "$(env_value "$key")" ] || { echo "Set $key in .env" >&2; exit 1; }
done
if [[ " ${MODULES[*]} " == *" agents/claude-desktop "* ]] && [ -z "$(env_value CLAUDE_DESKTOP_VERSION)" ]; then
  echo "Set CLAUDE_DESKTOP_VERSION in .env (bin/update-claude.py), or drop agents/claude-desktop from MODULES" >&2
  exit 1
fi

# Third-party tarballs that are not committed (downloads/ is ignored): fetch
# whatever is missing before building. To update one, delete it first.
bin/fetch-antigravity.py || { echo "Fetching the Antigravity tarballs failed; see above." >&2; exit 1; }

build_modules() {
  [ "${MODULES[0]}" = "base" ] || { echo "MODULES must start with base" >&2; exit 1; }

  local args=() key value parent="" m
  for key in "${BUILD_ENV_KEYS[@]}"; do
    value="$(env_value "$key")"
    [ -n "$value" ] && args+=(--build-arg "$key=$value")
  done

  for m in "${MODULES[@]}"; do
    echo "--- building module: $m"
    podman build -f "modules/$m.Dockerfile" -t "localhost/sandbox-${m##*/}" \
      ${parent:+--build-arg "PARENT=$parent"} ${args[@]+"${args[@]}"} .
    parent="localhost/sandbox-${m##*/}"
  done
}

current="$(state)"
previous=""
[ -f "$STATE_FILE" ] && previous="$(cat "$STATE_FILE")"

podman-compose -p "$PROJECT" down

if [ "${1:-}" = "--force" ] || [ "$current" != "$previous" ]; then
  echo "Tracked Dockerfile/compose files changed (or --force) - rebuilding images..."
  build_modules
  podman-compose -p "$PROJECT" build
  echo "$current" > "$STATE_FILE"
else
  echo "No changes to ${TRACKED_FILES[*]} since last build; skipping rebuild."
fi

bin/git-mounts.py
podman-compose -p "$PROJECT" -f docker-compose.yml -f compose.git.yml up -d

echo "Up. Run bin/claude-box.sh to start Claude Code."
