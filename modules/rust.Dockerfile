# Rust via rustup: stable toolchain with lint/format/IDE components, eza, and
# the extra toolchains projects pin (RUST_TOOLCHAINS in .env).
ARG PARENT=localhost/sandbox-base
FROM ${PARENT}

USER root
ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    ca-certificates \
    curl \
    pkg-config \
# some projects' .cargo/config.toml set `linker = "clang"` / `-fuse-ld=lld`
    clang \
    lld \
    && rm -rf /var/lib/apt/lists/*

ARG AGENT_USER=agent
USER ${AGENT_USER}

RUN curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs -o /tmp/rustup-init.sh \
    && sh /tmp/rustup-init.sh -y \
      --component rustfmt --component clippy --component rust-src --component rust-analyzer \
    && rm /tmp/rustup-init.sh
ENV PATH="/home/${AGENT_USER}/.cargo/bin:${PATH}"

# Not in Ubuntu 24.04's repos. --locked: newer dependency versions may not
# compile with this toolchain.
RUN cargo install eza --locked

# rustup fetches a rust-toolchain.toml pin from static.rust-lang.org, which the
# runtime firewall blocks; installing it at build time avoids that.
# RUST_TOOLCHAINS (from .env): space-separated, components after "+", e.g.
# "nightly-2026-07-15+rustc-codegen-cranelift-preview". bin/bootstrap.py warns
# when a project's rust-toolchain.toml asks for something not listed here.
ARG RUST_TOOLCHAINS=""
RUN set -e; \
    for spec in ${RUST_TOOLCHAINS}; do \
      toolchain="${spec%%+*}"; \
      args=""; \
      case "$spec" in *+*) \
        for c in $(echo "${spec#*+}" | tr '+' ' '); do args="$args --component $c"; done ;; \
      esac; \
      rustup toolchain install "$toolchain" $args; \
    done
