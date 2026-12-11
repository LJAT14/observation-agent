#!/usr/bin/env python3
"""PostToolUse hook on Write|Edit. Runs the deterministic checks the moment an
agent writes a file, so the agent sees its own mistakes and fixes them:

  work/raw/<hash>.json      -> python3 -m oa validate  (bad JSON = rewrite)
  output/artifacts/<id>.md  -> python3 -m oa check-artifact (bad quotes listed)

Exit 2 sends stderr back to the agent."""
import json
import os
import re
import subprocess
import sys


def project_rel(path: str) -> str:
    """Path relative to the project, with forward slashes. Handles Windows
    'C:\\x', Git Bash '/c/x', and paths on another drive (returned as '..')."""
    root = os.environ.get("CLAUDE_PROJECT_DIR", os.getcwd())
    fix = lambda p: re.sub(r"^/([a-zA-Z])/", r"\1:/", p) if os.name == "nt" else p
    try:
        rel = os.path.relpath(os.path.abspath(fix(path)), os.path.abspath(fix(root)))
    except ValueError:
        return ".."
    return rel.replace(os.sep, "/")


ev = json.load(sys.stdin)
path = (ev.get("tool_input") or {}).get("file_path", "")
root = os.environ.get("CLAUDE_PROJECT_DIR", os.getcwd())
rel = project_rel(path)

if rel.startswith("work/raw/") and rel.endswith(".json"):
    cmd = [sys.executable, "-m", "oa", "validate", path]
elif rel.startswith("output/artifacts/") and rel.endswith(".md") and "/rejected/" not in rel:
    cmd = [sys.executable, "-m", "oa", "check-artifact", path]
else:
    sys.exit(0)

env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
r = subprocess.run(cmd, cwd=root, capture_output=True, text=True, encoding="utf-8",
                   errors="replace", env=env)
if r.returncode != 0:
    sys.stderr.write(r.stderr or r.stdout)
    sys.exit(2)
sys.exit(0)
