# Egress proxy for the agent: squid, built with OpenSSL so it can read the
# server name (SNI) from TLS handshakes without decrypting anything.
FROM debian:bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    openssl \
    squid-openssl \
    && rm -rf /var/lib/apt/lists/*

# ssl-bump needs a certificate in its config even when it only peeks and
# splices; it is never presented to anyone.
RUN openssl req -new -newkey rsa:2048 -days 3650 -nodes -x509 \
      -subj "/CN=agent-sandbox-proxy-unused" \
      -keyout /etc/squid/bump.pem -out /etc/squid/bump.pem \
    && chown proxy:proxy /etc/squid/bump.pem \
    && chmod 600 /etc/squid/bump.pem \
    && mkdir -p /run/squid \
    && chown proxy:proxy /run/squid

USER proxy
ENTRYPOINT ["squid", "-N", "-f", "/etc/squid/squid.conf"]
