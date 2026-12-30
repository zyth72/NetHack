#!/usr/bin/env bash
# Many stdio clients start servers in their own working directory.
set -euo pipefail
cd "$(dirname "$0")/.."
exec build/venv/bin/python -m agent.server "$@"
