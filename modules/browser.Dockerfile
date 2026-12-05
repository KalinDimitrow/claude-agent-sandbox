# Google Chrome as the sandbox's browser: opens sign-in pages for Antigravity
# and Claude Desktop (xdg-open finds it), and serves Antigravity's browser
# agent. Ubuntu 24.04 ships Chromium and Firefox only as snaps, which do not
# run in containers, so Chrome comes from Google's apt repository.
#
# Google's repository keeps only the newest Chrome, so it cannot be pinned:
# a rebuild of this module installs whatever is current.
ARG PARENT=localhost/sandbox-desktop
FROM ${PARENT}

USER root
ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    gnupg \
    xdg-utils \
    && rm -rf /var/lib/apt/lists/*

# Google's key file also holds an obsolete 1024-bit DSA key; only the active
# signing key (fingerprint from google.com/linuxrepositories) is trusted.
ARG CHROME_KEY_FINGERPRINT=EB4C1BFD4F042F6DDDCCEC917721F63BD38B4796
RUN set -e; \
    export GNUPGHOME="$(mktemp -d)"; \
    curl -fsSL https://dl.google.com/linux/linux_signing_key.pub -o /tmp/google.pub; \
    gpg --batch --import /tmp/google.pub; \
    gpg --batch --list-keys "$CHROME_KEY_FINGERPRINT" >/dev/null \
      || { echo "Google's key file lacks $CHROME_KEY_FINGERPRINT" >&2; exit 1; }; \
    gpg --batch --export "$CHROME_KEY_FINGERPRINT" > /usr/share/keyrings/google-chrome.gpg; \
    rm -rf "$GNUPGHOME" /tmp/google.pub; \
    echo "deb [arch=amd64 signed-by=/usr/share/keyrings/google-chrome.gpg] https://dl.google.com/linux/chrome/deb/ stable main" \
      > /etc/apt/sources.list.d/google-chrome.list; \
    printf 'repo_add_once="false"\nrepo_reenable_on_distupgrade="false"\n' > /etc/default/google-chrome

RUN apt-get update \
    && apt-get install -y --no-install-recommends google-chrome-stable \
    && rm -rf /var/lib/apt/lists/*

# Proxy as managed policy, so it holds however Chrome is started (by the
# wrapper below, or directly by Antigravity's browser agent). The address is
# the proxy's fixed one from docker-compose.yml.
RUN mkdir -p /etc/opt/chrome/policies/managed \
    && printf '%s\n' '{' \
      '  "ProxyMode": "fixed_servers",' \
      '  "ProxyServer": "http://10.213.47.2:3128",' \
      '  "ProxyBypassList": "localhost;127.0.0.1"' \
      '}' > /etc/opt/chrome/policies/managed/sandbox-proxy.json

# The browser xdg-open uses: Wayland only (X11 is not shared), and no
# Chromium sandbox (it needs privileges the container denies; the container
# is the sandbox).
RUN printf '%s\n' '#!/bin/sh' \
      'exec google-chrome-stable --ozone-platform=wayland --no-sandbox --no-first-run "$@"' \
      > /usr/local/bin/sandbox-browser \
    && chmod +x /usr/local/bin/sandbox-browser \
    && printf '%s\n' '[Desktop Entry]' 'Type=Application' 'Name=Sandbox browser' \
      'Exec=sandbox-browser %u' 'NoDisplay=true' \
      'MimeType=text/html;x-scheme-handler/http;x-scheme-handler/https;' \
      > /usr/share/applications/sandbox-browser.desktop \
    && printf '%s\n' '[Default Applications]' \
      'text/html=sandbox-browser.desktop' \
      'x-scheme-handler/http=sandbox-browser.desktop' \
      'x-scheme-handler/https=sandbox-browser.desktop' \
      > /etc/xdg/mimeapps.list
ENV BROWSER=sandbox-browser

ARG AGENT_USER=agent
RUN mkdir -p "/home/${AGENT_USER}/.config" \
    && chown "${AGENT_USER}:${AGENT_USER}" "/home/${AGENT_USER}/.config"
USER ${AGENT_USER}
