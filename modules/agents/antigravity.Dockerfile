# Google Antigravity: the 2.0 app, the IDE and the agy CLI, from the tarballs
# bin/fetch-antigravity.py puts into downloads/ (not committed; bin/rebuild.sh
# fetches whatever is missing). Started by bin/claude-box.sh --antigravity,
# --antigravity-ide or --agy. Sign-in opens the browser module's Chrome.
ARG PARENT=localhost/sandbox-browser
FROM ${PARENT}

USER root
ARG DEBIAN_FRONTEND=noninteractive
# Electron runtime libraries; the tarballs bring no dependencies of their own.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libasound2t64 \
    libatk-bridge2.0-0t64 \
    libgbm1 \
    libgtk-3-0t64 \
    libnss3 \
    libsecret-1-0 \
    libxss1 \
    libxtst6 \
    xdg-utils \
    && rm -rf /var/lib/apt/lists/*

COPY downloads/antigravity-linux-x64.tar.gz \
     downloads/antigravity-ide-linux-x64.tar.gz \
     downloads/antigravity-cli-linux-x64.tar.gz \
     /tmp/antigravity/

# Each tarball goes to its own folder; the program inside is looked up from a
# short list of likely names, and the build stops with a listing if none fits.
RUN set -e; \
    install_one() { \
      archive="$1"; dir="$2"; link="$3"; shift 3; \
      mkdir -p "$dir"; tar -xzf "$archive" -C "$dir"; \
      for name in "$@"; do \
        found=$(find "$dir" -maxdepth 3 -type f -name "$name" -perm -u+x | head -1); \
        if [ -n "$found" ]; then ln -s "$found" "/usr/local/bin/$link"; echo "$link -> $found"; return 0; fi; \
      done; \
      echo "No program named $* in $archive. Its contents:" >&2; \
      find "$dir" -maxdepth 3 | head -60 >&2; exit 1; \
    }; \
    install_one /tmp/antigravity/antigravity-linux-x64.tar.gz /opt/antigravity/app \
      antigravity antigravity Antigravity; \
    install_one /tmp/antigravity/antigravity-ide-linux-x64.tar.gz /opt/antigravity/ide \
      antigravity-ide antigravity antigravity-ide "Antigravity IDE"; \
    install_one /tmp/antigravity/antigravity-cli-linux-x64.tar.gz /opt/antigravity/cli \
      agy agy antigravity-cli antigravity; \
    rm -rf /tmp/antigravity

# Updates come from a new tarball and a rebuild, not from inside the container.
ENV AGY_CLI_DISABLE_AUTO_UPDATE=true

# Mount points for the volumes in docker-compose.yml (settings, sign-in,
# extensions), created here so they inherit the agent user's ownership.
ARG AGENT_USER=agent
RUN for d in .config .gemini .antigravity; do \
      mkdir -p "/home/${AGENT_USER}/$d"; chown "${AGENT_USER}:${AGENT_USER}" "/home/${AGENT_USER}/$d"; \
    done
USER ${AGENT_USER}
