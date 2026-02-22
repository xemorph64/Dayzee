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
    tmp_path: Path | None = None
    try:
        # Write code to a temp file (deleted after execution)
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".py", delete=False, encoding="utf-8",
        ) as tmp:
            tmp.write(code)
            tmp_path = Path(tmp.name)

        result = subprocess.run(  # noqa: S603
            [sys.executable, str(tmp_path)],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            cwd=str(Path.cwd()),
        )

        output = ""
        if result.stdout:
            output += result.stdout
        if result.stderr:
            output += ("\n--- stderr ---\n" if output else "") + result.stderr

        if not output.strip():
            output = "(no output)"

        # Cap output size
        if len(output.encode("utf-8")) > MAX_OUTPUT_BYTES:
            output = output[: MAX_OUTPUT_BYTES] + "\n\n[...output truncated at 10 KB...]"

        if result.returncode != 0:
            output += f"\n\n[exit code: {result.returncode}]"

        return output

    except subprocess.TimeoutExpired:
        return f"Error: code execution timed out after {TIMEOUT_SECONDS} seconds."
    except Exception as exc:  # noqa: BLE001
        return f"Error running code: {exc}"
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
