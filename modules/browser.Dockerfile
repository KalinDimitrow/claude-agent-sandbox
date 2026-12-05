# Google Chrome for Antigravity's browser agent and for web pages the apps
# open, plus sandbox-open, which decides where an address goes: Google
# sign-in pages are not opened here at all but handed to the host
# (bin/claude-box.sh --signin), so no Google session lives in the container.
# Ubuntu 24.04 ships Chromium and Firefox only as snaps, which do not run in
# containers, so Chrome comes from Google's apt repository.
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

# Managed policies, so they hold however Chrome is started (by the wrapper
# below, or directly by Antigravity's browser agent): the proxy (its fixed
# address from docker-compose.yml), and nothing that would store an account
# in the container: no sign-in to Chrome itself, no sync, no saved passwords.
RUN mkdir -p /etc/opt/chrome/policies/managed \
    && printf '%s\n' '{' \
      '  "ProxyMode": "fixed_servers",' \
      '  "ProxyServer": "http://10.213.47.2:3128",' \
      '  "ProxyBypassList": "localhost;127.0.0.1",' \
      '  "BrowserSignin": 0,' \
      '  "SyncDisabled": true,' \
      '  "PasswordManagerEnabled": false' \
      '}' > /etc/opt/chrome/policies/managed/sandbox.json

# sandbox-browser: Chrome with Wayland only (X11 is not shared), no
# Chromium sandbox (it needs privileges the container denies; the container
# is the sandbox) and a throwaway profile in /tmp, gone with the container.
# sandbox-open: what xdg-open (and so the apps) use for addresses. Google
# sign-in pages go to /tmp/sandbox-signin/url for the host to open in your
# own browser; everything else opens in sandbox-browser.
COPY modules/browser/sandbox-open /usr/local/bin/sandbox-open
RUN printf '%s\n' '#!/bin/sh' \
      'exec google-chrome-stable --ozone-platform=wayland --no-sandbox --no-first-run \' \
      '  --user-data-dir=/tmp/sandbox-browser-profile "$@"' \
      > /usr/local/bin/sandbox-browser \
    && chmod +x /usr/local/bin/sandbox-browser /usr/local/bin/sandbox-open \
    && printf '%s\n' '[Desktop Entry]' 'Type=Application' 'Name=Sandbox browser' \
      'Exec=sandbox-open %u' 'NoDisplay=true' \
      'MimeType=text/html;x-scheme-handler/http;x-scheme-handler/https;' \
      > /usr/share/applications/sandbox-open.desktop \
    && printf '%s\n' '[Default Applications]' \
      'text/html=sandbox-open.desktop' \
      'x-scheme-handler/http=sandbox-open.desktop' \
      'x-scheme-handler/https=sandbox-open.desktop' \
      > /etc/xdg/mimeapps.list
ENV BROWSER=sandbox-open

ARG AGENT_USER=agent
RUN mkdir -p "/home/${AGENT_USER}/.config" \
    && chown "${AGENT_USER}:${AGENT_USER}" "/home/${AGENT_USER}/.config"
USER ${AGENT_USER}
