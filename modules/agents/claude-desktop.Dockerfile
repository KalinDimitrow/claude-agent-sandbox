# Claude Desktop (Linux beta): Chat and Claude Code in a window, from
# Anthropic's apt repository. Started by `bin/claude-box.sh --desktop`.
# Recommended packages are skipped: they are mainly QEMU for Cowork, which
# would need KVM inside the container, and a keyring, which the launcher
# replaces with --password-store=basic.
ARG PARENT=localhost/sandbox-desktop
FROM ${PARENT}

USER root
ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    gnupg \
    && rm -rf /var/lib/apt/lists/*

# The fingerprint is the one Anthropic's install guide names; any other key
# stops the build.
ARG CLAUDE_DESKTOP_KEY_FINGERPRINT=31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE
RUN set -e; \
    key=/usr/share/keyrings/claude-desktop-archive-keyring.asc; \
    curl -fsSLo "$key" https://downloads.claude.ai/claude-desktop/key.asc; \
    fingerprints=$(gpg --show-keys --with-colons "$key" \
      | awk -F: '$1 == "pub" {p = 1; next} p && $1 == "fpr" {print $10; p = 0}'); \
    if [ "$fingerprints" != "$CLAUDE_DESKTOP_KEY_FINGERPRINT" ]; then \
      echo "Unexpected signing key for the Claude Desktop repository: $fingerprints" >&2; exit 1; \
    fi; \
    echo "deb [arch=amd64,arm64 signed-by=$key] https://downloads.claude.ai/claude-desktop/apt/stable stable main" \
      > /etc/apt/sources.list.d/claude-desktop.list

# From .env through bin/rebuild.sh; no default, like CLAUDE_VERSION.
ARG CLAUDE_DESKTOP_VERSION
RUN test -n "${CLAUDE_DESKTOP_VERSION}" || { echo "Set CLAUDE_DESKTOP_VERSION in .env (bin/update-claude.py)" >&2; exit 1; }; \
    apt-get update \
    && apt-get install -y --no-install-recommends "claude-desktop=${CLAUDE_DESKTOP_VERSION}" \
    && rm -rf /var/lib/apt/lists/*

# Mount point for the claude-desktop-config volume (sign-in, settings);
# created here so the volume inherits the agent user's ownership.
ARG AGENT_USER=agent
RUN mkdir -p "/home/${AGENT_USER}/.config/Claude" \
    && chown -R "${AGENT_USER}:${AGENT_USER}" "/home/${AGENT_USER}/.config"
USER ${AGENT_USER}
