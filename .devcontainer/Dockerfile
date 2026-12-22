FROM mcr.microsoft.com/devcontainers/python:3.12

# uv: dependency manager and lock file (same version used to write uv.lock).
COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /uvx /usr/local/bin/

# gh: GitHub CLI, to open and follow pull requests from the container.
# chromium: headless browser for the web app's screenshots at 1280 and 390 px and the layout
# shift (CLS) measurements the design roadmap asks for. Both from Debian's own repositories.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends gh chromium \
    && rm -rf /var/lib/apt/lists/*

# just: command runner.
RUN curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh \
    | bash -s -- --to /usr/local/bin

# Node.js (current LTS) for the frontend in web/, from the official tarball with its checksum.
# Keep NODE_VERSION in step with web/.node-version and the CI job.
ARG NODE_VERSION=26.13.1
RUN set -eu; \
    arch="$(dpkg --print-architecture)"; \
    case "$arch" in amd64) node_arch=x64 ;; arm64) node_arch=arm64 ;; *) echo "unsupported: $arch"; exit 1 ;; esac; \
    file="node-v${NODE_VERSION}-linux-${node_arch}.tar.xz"; \
    cd /tmp; \
    curl --proto '=https' --tlsv1.2 -fsSLO "https://nodejs.org/dist/v${NODE_VERSION}/${file}"; \
    curl --proto '=https' --tlsv1.2 -fsSL "https://nodejs.org/dist/v${NODE_VERSION}/SHASUMS256.txt" \
        | grep " ${file}\$" | sha256sum -c -; \
    tar -xJf "$file" -C /usr/local --strip-components=1 --no-same-owner \
        --exclude='*.md' --exclude=LICENSE; \
    rm "$file"

# pnpm: the frontend's package manager (same version as "packageManager" in web/package.json).
ARG PNPM_VERSION=12.21.0
RUN npm install --global "pnpm@${PNPM_VERSION}" && pnpm --version
