#!/usr/bin/env bash
# Install the pinned CPU-only simulator. No firmware or GPU build is performed.
set -euo pipefail
exec python3 "$(dirname "$0")/install_x86sim.py" "$@"
