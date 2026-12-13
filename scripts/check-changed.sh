#!/usr/bin/env bash
# Runs the gate a change needs, as scripts/select_tests.py plans it. The pre-push hook and CI
# run exactly this (`just check-changed`), so a push and its PR check the same thing.
#
#   scripts/check-changed.sh <base> [all|api|web] [--full]
#
# <base> is compared through its merge base with HEAD. The area limits the run to one gate (each
# CI job runs its own); --full makes an area that runs at all run whole (master after a merge).
# Backend: lint, mypy, pyright and audit whole, then the selected tests with coverage of the
# touched modules (integration tests too, under scripts/test-lock.sh). Frontend: format, types,
# lint, build and audit whole, then `vitest related` on the selected files with coverage of the
# touched units. A change with no code runs nothing.
set -euo pipefail

base=${1:?usage: check-changed.sh <base> [all|api|web] [--full]}
area=${2:-all}
full=${3:-}
case "$area" in all | api | web) ;; *) echo "unknown area: $area" >&2; exit 2 ;; esac

fork=$(git merge-base HEAD "$base")
eval "$(python3 scripts/select_tests.py plan "$fork" ${full:+--full})"
echo "check-changed: $summary"
echo "check-changed: backend=$api frontend=$web (area: $area)"

if [ "$area" != web ] && [ "$api" != none ]; then
    just lint types pyright
    if [ "$api" = all ]; then
        just coverage
    elif [ ${#api_tests[@]} -gt 0 ]; then
        echo "check-changed: backend tests: ${api_tests[*]}"
        echo "check-changed: coverage of: ${api_modules[*]:-no module}"
        scripts/test-lock.sh run uv run python scripts/module_coverage.py \
            "${api_modules[@]}" --tests "${api_tests[@]}"
    else
        echo "check-changed: no backend test can be affected; static checks only"
    fi
    just audit
fi

if [ "$area" != api ] && [ "$web" != none ]; then
    if [ "$web" = all ]; then
        just web-check
    else
        cd web
        pnpm format:check
        pnpm typecheck # generates the client from openapi.json first
        pnpm lint
        targets=()
        for file in "${web_targets[@]}"; do
            if [ -e "$file" ]; then targets+=("$file"); fi # a deleted file: typecheck covers it
        done
        if $contract; then
            # Which generated files did the contract change? Generate the client of both versions
            # in sibling scratch folders (same relative imports) and compare them.
            scratch=$(mktemp -d)
            trap 'rm -rf "$scratch"' EXIT
            if git show "$fork:openapi.json" >"$scratch/old.json" 2>/dev/null; then
                ORVAL_INPUT="$scratch/old.json" ORVAL_OUTPUT="$scratch/old" pnpm exec orval >/dev/null
            fi
            ORVAL_INPUT=../openapi.json ORVAL_OUTPUT="$scratch/new" pnpm exec orval >/dev/null
            mkdir -p "$scratch/old"
            while IFS= read -r file; do
                if [ -n "$file" ]; then targets+=("src/api/generated/$file"); fi
            done < <(python3 ../scripts/select_tests.py changed-files "$scratch/old" "$scratch/new")
        fi
        if [ ${#targets[@]} -gt 0 ]; then
            echo "check-changed: frontend tests related to: ${targets[*]}"
            coverage=()
            for glob in "${web_coverage[@]}"; do coverage+=("--coverage.include=$glob"); done
            if [ ${#coverage[@]} -gt 0 ]; then
                echo "check-changed: coverage of: ${web_coverage[*]}"
                pnpm exec vitest related --run --passWithNoTests --coverage "${coverage[@]}" \
                    "${targets[@]}"
            else
                pnpm exec vitest related --run --passWithNoTests "${targets[@]}"
            fi
        else
            echo "check-changed: no frontend test can be affected; static checks only"
        fi
        pnpm exec vite build
        pnpm run audit
        cd ..
    fi
fi

echo "check-changed: passed (backend: $api, frontend: $web)"
