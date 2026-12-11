#!/usr/bin/env bash
# One command: full unattended run on your Claude Code subscription, then the dashboard.
# Re-running skips finished batches, synthesis and drafts (all keyed by content hashes).
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p work
start=$(date +%s)
./bin/py -m pytest -q
MSYS_NO_PATHCONV=1 claude -p "/observe" --model sonnet --permission-mode acceptEdits --output-format text | tee -a work/claude_run.txt
echo "Run took $(( $(date +%s) - start ))s"
./bin/py -m oa serve
