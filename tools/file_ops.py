"""
tools/file_ops.py — Read and write files on disk.

Tools provided:
    read_file  (Tier.LOW)    — Read a file, return its contents as a string.
    write_file (Tier.MEDIUM) — Write or overwrite a file on disk.
    list_dir   (Tier.LOW)    — List the contents of a directory.

Security:
    write_file and list_dir are Tier.MEDIUM — the user must confirm before
    Dayzee writes anything to disk.
"""

from __future__ import annotations

import os
from pathlib import Path

from tools.registry import Tier, tool


MAX_FILE_BYTES = 50 * 1024  # 50 KB read limit


@tool(
    description=(
        "Read a file from disk and return its contents as a string. "
        "Handles text files only; returns an error message for binary files. "
        "Files larger than 50 KB are truncated with a note."
    ),
    tier=Tier.LOW,
)
def read_file(path: str) -> str:
    """Read a file and return its contents as a string.

    Handles common failure cases gracefully:
      - FileNotFoundError    → returns a descriptive error string.
      - Binary files         → returns "[binary file, cannot display]".
      - Files > 50 KB        → returns first 50 KB with a truncation note.
      - PermissionError      → returns a descriptive error string.

    Args:
        path: Absolute or relative path to the file.

    Returns:
        File contents as a string, or an error description string.
    """
    target = Path(path)
    if not target.exists():
        return f"Error: File not found: {path}"
    if not target.is_file():
        return f"Error: '{path}' is a directory, not a file."

    size = target.stat().st_size
    truncated = size > MAX_FILE_BYTES

    try:
        raw = target.read_bytes()
        # Quick binary detection: any null bytes→ binary
        if b"\x00" in raw[:8192]:
            return f"[binary file: {path} ({size:,} bytes) — cannot display as text]"
        text = raw[:MAX_FILE_BYTES].decode("utf-8", errors="replace")
    except PermissionError:
        return f"Error: Permission denied reading '{path}'."
    except OSError as exc:
        return f"Error reading '{path}': {exc}"

    suffix = (
        f"\n\n[...truncated — showing first 50 KB of {size:,} byte file...]"
        if truncated else ""
    )
    return text + suffix


@tool(
    description=(
        "Write text content to a file on disk. "
        "Creates the file if it does not exist; overwrites it if it does. "
        "Parent directories are created automatically."
    ),
    tier=Tier.MEDIUM,
)
def write_file(path: str, content: str) -> str:
    """Write a string to a file, creating parent directories as needed.

    Args:
        path:    Absolute or relative path to the target file.
        content: The text to write.

    Returns:
        A success message with the file path and byte count, or an error string.
    """
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        encoded = content.encode("utf-8")
        target.write_bytes(encoded)
        return f"Wrote {len(encoded):,} bytes to '{path}'."
    except PermissionError:
        return f"Error: Permission denied writing to '{path}'."
    except OSError as exc:
        return f"Error writing to '{path}': {exc}"


@tool(
    description=(
        "List the contents of a directory. "
        "Returns a formatted list of files and subdirectories."
    ),
    tier=Tier.LOW,
)
def list_dir(path: str = ".") -> str:
    """List files and subdirectories at a given path.

    Args:
        path: Directory path to list. Defaults to the current working directory.

    Returns:
        Formatted string listing the directory contents, or an error string.
    """
    target = Path(path)
    if not target.exists():
        return f"Error: Path not found: {path}"
    if not target.is_dir():
        return f"Error: '{path}' is a file, not a directory."

    try:
        entries = sorted(target.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
    except PermissionError:
        return f"Error: Permission denied listing '{path}'."

    if not entries:
        return f"Directory '{path}' is empty."

    lines = [f"Contents of '{target.resolve()}':"]
    for entry in entries:
        if entry.is_dir():
            lines.append(f"  [dir]  {entry.name}/")
        else:
            size = entry.stat().st_size
            lines.append(f"  [file] {entry.name}  ({size:,} bytes)")

    return "\n".join(lines)
