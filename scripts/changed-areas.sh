#!/usr/bin/env bash
# Which gates does a change need? One classifier for `just check-changed` (pre-push) and CI. CI
# runs each gate it picks whole; the pre-push hook narrows the backend to the unit tests of the
# modules scripts/affected_modules.py picks.
#
#   scripts/changed-areas.sh <base-commit>
#
# Compares the working tree (plus untracked files) with <base-commit> and prints, on stdout,
# one `name=true|false` line per gate, ready for `eval` or for $GITHUB_OUTPUT:
#
#   api  the backend gate (just api-check)
#   web  the frontend gate (just web-check)
#
# Rules:
#   - Documentation and tooling config that ships no code (*.md anywhere, .claude/, .githooks/,
#     .devcontainer/, .gitignore, .env.example) runs nothing.
#   - Only web/ runs web.
#   - openapi.json (the contract) runs both.
#   - Anything else is backend, which can change the contract the web app is generated from,
#     so it runs both. Unknown files are treated as backend: failing safe beats skipping a gate.
set -euo pipefail

base=${1:?usage: changed-areas.sh <base-commit>}

files=$( { git diff --name-only "$base"; git ls-files --others --exclude-standard; } | sort -u)

api=false
web=false
while IFS= read -r file; do
    case "$file" in
        "") ;;
        openapi.json) api=true ;;
        *.md | .claude/* | .githooks/* | .devcontainer/* | .gitignore | .env.example) ;;
        web/*) web=true ;;
        *) api=true ;;
    esac
done <<< "$files"

# A backend change can move the contract, so the web unit tests run against it too.
if $api; then web=true; fi

echo "api=$api"
echo "web=$web"
