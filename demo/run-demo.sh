#!/usr/bin/env bash
# AEGIS 90-Second Live Demonstration Runner (POSIX Bash)
set -e

SPEED="${1:-2.0}"
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

echo ">>> Starting AEGIS 90-Second Autonomous SRE Live Demo..."
if [ -f ".venv/bin/python" ]; then
    .venv/bin/python demo/demo_runner.py "$SPEED"
else
    python3 demo/demo_runner.py "$SPEED"
fi
