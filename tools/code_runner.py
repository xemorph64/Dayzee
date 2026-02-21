"""
tools/code_runner.py — Execute code snippets in a sandboxed subprocess.

Tools provided:
    run_python (Tier.MEDIUM) — Execute a Python snippet, capture stdout/stderr.

Safety constraints:
  - Hard timeout: 30 seconds. Process is killed after timeout.
  - No network access in the subprocess (future: seccomp / restricted env).
  - Output capped at 10 KB to prevent flooding the context window.
  - Tier.MEDIUM: requires user confirmation before running.

Phase 1 implementation: subprocess with timeout. Real sandboxing (Docker,
restricted Python env) is a Phase 2+ enhancement.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from tools.registry import Tier, tool


TIMEOUT_SECONDS = 30
MAX_OUTPUT_BYTES = 10 * 1024  # 10 KB


@tool(
    description=(
        "Execute a Python code snippet and return its stdout and stderr output. "
        "Useful for running calculations, data transformations, or testing logic. "
        "Hard timeout: 30 seconds. Output is capped at 10 KB."
    ),
    tier=Tier.MEDIUM,
)
def run_python(code: str) -> str:
    """Run a Python snippet in a subprocess and return its output.

    Writes the code to a temporary file, executes it with the current
    Python interpreter, and captures stdout + stderr.

    Args:
        code: Python source code to execute.

    Returns:
        Combined stdout and stderr as a string. Includes a timeout or
        error note as appropriate.

    Raises:
        Never raises — all exceptions are caught and returned as strings.
    """
    raise NotImplementedError
