#!/bin/bash
# Start the sandbox if needed, REFUSE to continue unless the network checks
# pass (only the proxy's allowed hosts are reachable), then run Claude inside
# the container.
#
#   claude-box.sh          interactive Claude Code in your terminal
#   claude-box.sh --acp    ACP adapter on stdin/stdout, for JetBrains IDEs
#                          (register it in ~/.jetbrains/acp.json)
#   claude-box.sh --acp-test   hand-made ACP handshake, to debug connection errors
#   claude-box.sh --desktop          Claude Desktop in a window on your Wayland session
#   claude-box.sh --antigravity      Antigravity 2.0 app, likewise
#   claude-box.sh --antigravity-ide  Antigravity IDE, likewise
#   claude-box.sh --agy [args]       Antigravity's agy CLI in your terminal
#   claude-box.sh --signin           finish a Google sign-in an app asked for,
#                                    in your own browser on the host
set -euo pipefail
# Scripts live in bin/; work from the sandbox root (compose file, .env, modules/).
cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.."

PROJECT="$(grep -E '^COMPOSE_PROJECT_NAME=' .env 2>/dev/null | tail -1 | cut -d= -f2- || true)"
[ -n "$PROJECT" ] || { echo "Set COMPOSE_PROJECT_NAME in .env" >&2; exit 1; }
PROXY="${PROJECT}_proxy_container"
AGENT="${PROJECT}_claude_container"

refuse() {
  echo "Network check failed: $1. Stopping the agent." >&2
  podman stop "$AGENT" >/dev/null 2>&1 || true
  podman logs --tail 15 "$PROXY" >&2 2>&1 || true
  exit 1
}

# From inside the agent: allowed hosts work through the proxy, nothing else does.
verify_network() {
  local reach=(podman exec "$AGENT" curl -s -o /dev/null --max-time 10)
  local ok=""
  for _ in $(seq 1 15); do   # the proxy may still be starting
    if "${reach[@]}" https://api.anthropic.com; then ok=1; break; fi
    sleep 1
  done
  [ -n "$ok" ] || refuse "api.anthropic.com is not reachable through the proxy"
  "${reach[@]}" https://example.com && refuse "example.com is reachable (not on the allowlist)"
  "${reach[@]}" https://api.github.com && refuse "api.github.com is reachable (not on the allowlist)"
  "${reach[@]}" --noproxy '*' https://1.1.1.1 && refuse "the agent has a direct route out"
  podman exec "$AGENT" getent hosts example.com >/dev/null && refuse "the agent can resolve names itself (DNS)"
  return 0
}

ensure_up() {
  local running
  running=$(podman container inspect -f '{{.State.Running}}' "$AGENT" 2>/dev/null || echo false)
  if [ "$running" != "true" ]; then
    podman-compose -p "$PROJECT" down >/dev/null 2>&1 || true
    bin/git-mounts.py
    podman-compose -p "$PROJECT" -f docker-compose.yml -f compose.git.yml up -d
  fi
  verify_network

  # Skills: agent-home/ here on the host (this copy is trusted), and every
  # project in WORKTREES with a .claude/skills-manifest.txt inside the
  # container (those files are the agent's to edit, so not on the host).
  bin/skills.py --home agent-home >/dev/null \
    || echo "WARNING: syncing agent-home skills failed" >&2
  podman exec "$AGENT" /opt/agent-sandbox/bin/skills.py --all "$pd" >/dev/null \
    || echo "WARNING: syncing project skills failed; run /opt/agent-sandbox/bin/skills.py --all $pd in the sandbox" >&2
}

pd=""
# Fail early, with a readable message, if WORKTREES in .env is unusable.
# (podman-compose does not expand "~", and then fails with a cryptic traceback.)
if [ -f .env ]; then
  pd=$(grep -E '^WORKTREES=' .env | tail -1 | cut -d= -f2- || true)
  case "$pd" in
    /*) ;;
    *) echo "WORKTREES in .env must be a full path starting with / (got: '${pd}'). Do not use ~." >&2
       exit 1 ;;
  esac
  [ -d "$pd" ] || { echo "WORKTREES does not exist: $pd" >&2; exit 1; }
fi

# In --acp mode stdout carries the protocol, so ALL setup output goes to stderr,
# and setup must not read stdin (the IDE may already be sending messages).
ensure_up >&2 </dev/null

# Desktop apps run detached in the sandbox, with their windows on the host's
# Wayland session. Electron flags: Wayland only (X11 is not shared); no
# Chromium sandbox (it needs setuid or new privileges, which the container
# denies, and the container is the sandbox); secrets kept in the app's volume
# instead of a desktop keyring; the proxy set explicitly, as Chromium does not
# always read HTTPS_PROXY. The log goes to /tmp/<app>.log in the container.
launch_app() {
  local app="$1" log="/tmp/$1.log"
  podman exec -d "$AGENT" sh -c "exec $app \
      --ozone-platform=wayland \
      --no-sandbox \
      --password-store=basic \
      --proxy-server=\"\$HTTPS_PROXY\" \
      >$log 2>&1"
  echo "$app is starting. If no window appears:" >&2
  echo "  podman exec $AGENT tail -30 $log" >&2
  echo "  podman logs $PROXY | grep TCP_DENIED     # hosts the proxy blocked" >&2
  exit 0
}

case "${1:-}" in
  --desktop)         launch_app claude-desktop ;;
  --antigravity)     launch_app antigravity ;;
  --antigravity-ide) launch_app antigravity-ide ;;
  # Without a browser or display, agy offers its code sign-in: open the
  # address it prints on the host, paste the code back.
  --agy)             shift; exec podman exec -it "$AGENT" \
                       env -u BROWSER -u WAYLAND_DISPLAY -u DISPLAY agy "$@" ;;
  --signin)          exec bin/signin.py "$AGENT" ;;
esac

if [ "${1:-}" = "--acp-test" ]; then
  # Debug aid: do the ACP handshake by hand and show what the adapter says.
  [ -n "${pd:-}" ] || { echo "--acp-test needs WORKTREES in .env" >&2; exit 1; }
  echo "Sending initialize + session/new (cwd=$pd) to the adapter; waiting ${ACP_TEST_WAIT:-25}s for replies..." >&2
  {
    printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":1,"clientCapabilities":{}}}'
    printf '%s\n' "{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"session/new\",\"params\":{\"cwd\":\"$pd\",\"mcpServers\":[]}}"
    sleep "${ACP_TEST_WAIT:-25}"
  } | podman exec -i "$AGENT" claude-agent-acp
  exit 0
fi

if [ "${1:-}" = "--acp" ]; then
  shift
  # The IDE may add flags of its own. "--cli" means "run Claude Code's own CLI"
  # (used for the IDE's log-in step); the adapter itself does not accept it.
  cli=""; args=()
  for a in "$@"; do
    if [ "$a" = "--cli" ]; then cli=1; else args+=("$a"); fi
  done
  if [ -n "$cli" ]; then
    # Drop adapter-only flags that plain `claude` does not understand.
    cli_args=()
    for a in ${args[@]+"${args[@]}"}; do
      [ "$a" = "--hide-claude-auth" ] || cli_args+=("$a")
    done
    tty_flag=""; [ -t 0 ] && tty_flag="-t"
    # shellcheck disable=SC2086
    exec podman exec -i $tty_flag "$AGENT" claude ${cli_args[@]+"${cli_args[@]}"}
  fi
  # Normal ACP session. No -t: a TTY would corrupt the protocol stream.
  exec podman exec -i "$AGENT" claude-agent-acp ${args[@]+"${args[@]}"}
fi
exec podman exec -it "$AGENT" claude "$@"
