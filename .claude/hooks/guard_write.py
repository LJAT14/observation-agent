#!/usr/bin/env python3
"""PreToolUse hook on Write|Edit: agents may only write inside the allowed paths.
Exit 2 blocks the call and tells the agent why."""
import json
import os
import re
import sys

ALLOWED = ("work/raw/", "work/processes.raw.json", "output/artifacts/")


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
if rel.startswith("..") or not any(rel == a or rel.startswith(a) for a in ALLOWED):
    print(f"Blocked: agents may write only to {', '.join(ALLOWED)} (got {rel}).", file=sys.stderr)
    sys.exit(2)
sys.exit(0)
