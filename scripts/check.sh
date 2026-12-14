#!/usr/bin/env bash
# Lint and unit tests of every folder, each with its own import path (no Azure call). Used locally and by CI.
set -euo pipefail
cd "$(dirname "$0")/.."

uvx ruff check services scripts eval tests
uvx ruff format --check services scripts eval tests

run_tests() {
  local import_path="$1" tests_folder="$2"
  echo "== $tests_folder"
  PYTHONPATH="$import_path" uv run python -m unittest discover -s "$tests_folder"
}
run_tests services/mcp-server services/mcp-server/tests
run_tests services/agent services/agent/tests
run_tests services/agent:services/mcp-server tests/contracts
run_tests services/mcp-server:scripts/test-data scripts/test-data/tests
run_tests services/mcp-server:eval eval/tests
