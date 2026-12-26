#!/usr/bin/env bash
# Run the same checks as CI, in parallel.
set -euo pipefail
cd "$(dirname "$0")"
uv sync --quiet

pids=()
uv run --no-sync ruff check . & pids+=($!)
uv run --no-sync ruff format --check . & pids+=($!)
uv run --no-sync mypy & pids+=($!)
uv run --no-sync pytest -q -p no:cacheprovider tests/unit tests/integration & pids+=($!)
uv run --no-sync pytest -q -p no:cacheprovider tests/e2e & pids+=($!)

failed=0
for pid in "${pids[@]}"; do
    wait "$pid" || failed=1
done
exit "$failed"
