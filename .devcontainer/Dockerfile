FROM mcr.microsoft.com/devcontainers/python:3.12

# uv: dependency manager and lock file (same version used to write uv.lock).
COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /uvx /usr/local/bin/

# just: command runner.
RUN curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh \
    | bash -s -- --to /usr/local/bin
