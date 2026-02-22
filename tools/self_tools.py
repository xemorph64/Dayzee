"""
tools/self_tools.py — Tools for Dayzee's self-awareness and self-modification.

Tools provided:
    search_own_code  (Tier.LOW)     — RAG search against Dayzee's indexed source.
    read_self_model  (Tier.LOW)     — Read Dayzee's self-model document.
    propose_edit     (Tier.CRITICAL) — Propose a self-modification diff for approval.
    git_rollback     (Tier.HIGH)    — Revert a file to a previous git version.

Security:
    - search_own_code and read_self_model are Tier.LOW (read-only).
    - propose_edit is Tier.CRITICAL — requires PIN authentication.
    - git_rollback is Tier.HIGH — requires user confirmation.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Optional

from loguru import logger

from tools.registry import Tier, tool


# ---------------------------------------------------------------------------
# Module-level references (set by bootstrap via set_* functions)
# ---------------------------------------------------------------------------

_vector_store = None
_self_model = None
_project_root: Optional[Path] = None


def set_vector_store(vs) -> None:
    """Inject the VectorStore reference for self-code retrieval."""
    global _vector_store
    _vector_store = vs


def set_self_model(sm) -> None:
    """Inject the SelfModel reference."""
    global _self_model
    _self_model = sm


def set_project_root(root: Path) -> None:
    """Inject the project root path for git operations."""
    global _project_root
    _project_root = root


# ---------------------------------------------------------------------------
# Self-awareness tools
# ---------------------------------------------------------------------------

@tool(
    description=(
        "Search Dayzee's own indexed source code using semantic similarity. "
        "Returns the most relevant code snippets matching the query. "
        "Use this to understand how a specific feature is implemented, "
        "find where a function is defined, or explore the codebase."
    ),
    tier=Tier.LOW,
    parameters={
        "query": {
            "type": "string",
            "description": "Natural language query about the codebase, e.g. 'how does intent classification work'",
        },
        "n": {
            "type": "integer",
            "description": "Number of results to return (default: 5)",
        },
    },
)
def search_own_code(query: str, n: int = 5) -> str:
    """Search Dayzee's own source code via the vector store.

    Queries the ``dayzee_docs`` collection in ChromaDB for semantically
    similar code snippets.

    Args:
        query: Natural language question about the codebase.
        n:     Number of results to return (default: 5).

    Returns:
        Formatted string with matching code snippets and their source files.
    """
    if _vector_store is None:
        return "Error: Vector store not available. Source code has not been indexed."

    try:
        results = _vector_store.search("dayzee_docs", query, n=n)
    except Exception as exc:  # noqa: BLE001
        return f"Error searching source code: {exc}"

    if not results:
        return "No matching code found for that query."

    lines = [f"Found {len(results)} relevant code snippet(s):\n"]
    for i, r in enumerate(results, 1):
        source = r["metadata"].get("source", "unknown")
        distance = r["distance"]
        text = r["text"][:800]  # Cap each snippet
        lines.append(f"--- [{i}] {source} (distance: {distance:.3f}) ---")
        lines.append(text)
        lines.append("")

    return "\n".join(lines)


@tool(
    description=(
        "Read Dayzee's self-model document — a living summary of strengths, "
        "weaknesses, user preferences, and improvement history. Use this to "
        "understand Dayzee's current capabilities and known limitations."
    ),
    tier=Tier.LOW,
)
def read_self_model() -> str:
    """Read the self-model document.

    Returns:
        The full text of data/self_model.md, or a summary if the file
        is too large.
    """
    if _self_model is None:
        return "Error: Self-model not initialised."

    try:
        return _self_model.read()
    except Exception as exc:  # noqa: BLE001
        return f"Error reading self-model: {exc}"


# ---------------------------------------------------------------------------
# Self-modification tools
# ---------------------------------------------------------------------------

@tool(
    description=(
        "Propose a modification to one of Dayzee's own source files. "
        "This creates a backup of the original file, applies the edit, "
        "commits the change to git with an AI-written message, and "
        "re-indexes the modified file into ChromaDB. "
        "TIER CRITICAL — requires PIN authentication. "
        "The file security/permissions.py CANNOT be modified."
    ),
    tier=Tier.CRITICAL,
    parameters={
        "file_path": {
            "type": "string",
            "description": "Relative path to the file to modify (e.g. 'core/brain.py')",
        },
        "original_text": {
            "type": "string",
            "description": "The exact text in the file to replace",
        },
        "new_text": {
            "type": "string",
            "description": "The replacement text",
        },
        "reasoning": {
            "type": "string",
            "description": "Explanation of why this change improves Dayzee",
        },
    },
)
def propose_edit(
    file_path: str,
    original_text: str,
    new_text: str,
    reasoning: str,
) -> str:
    """Apply a self-modification to Dayzee's source code.

    Workflow:
        1. Validate the target file exists and is not a protected file.
        2. Backup the original to ``data/backups/``.
        3. Apply the text replacement.
        4. Git commit with the reasoning as the commit message.
        5. Re-index the modified file into ChromaDB.
        6. Log the change in the self-model improvement history.

    Args:
        file_path:     Relative path from project root.
        original_text: Exact text to find and replace.
        new_text:      Replacement text.
        reasoning:     AI-written explanation of the change.

    Returns:
        Success or error message string.
    """
    if _project_root is None:
        return "Error: Project root not set."

    # Security: NEVER allow modification of security module
    protected = {"security/permissions.py", "security\\permissions.py"}
    if file_path.replace("\\", "/") in {p.replace("\\", "/") for p in protected}:
        return "Error: security/permissions.py is protected and cannot be modified by Dayzee."

    target = _project_root / file_path
    if not target.is_file():
        return f"Error: File not found: {file_path}"

    try:
        content = target.read_text(encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        return f"Error reading file: {exc}"

    if original_text not in content:
        return "Error: The original_text was not found in the file. No changes made."

    # Count occurrences — must be exactly one
    count = content.count(original_text)
    if count > 1:
        return f"Error: original_text matches {count} locations. Must match exactly one."

    # 1. Backup
    backup_dir = _project_root / "data" / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_name = file_path.replace("/", "_").replace("\\", "_")
    backup_path = backup_dir / f"{safe_name}.{timestamp}.bak"
    shutil.copy2(target, backup_path)
    logger.info("Backed up {} → {}", file_path, backup_path)

    # 2. Apply edit
    new_content = content.replace(original_text, new_text, 1)
    target.write_text(new_content, encoding="utf-8")
    logger.info("Applied self-edit to {}", file_path)

    # 3. Git commit
    commit_msg = f"self({file_path}): {reasoning[:80]}"
    try:
        subprocess.run(
            ["git", "add", str(target)],
            cwd=str(_project_root),
            capture_output=True,
            timeout=10,
        )
        subprocess.run(
            ["git", "commit", "-m", commit_msg],
            cwd=str(_project_root),
            capture_output=True,
            timeout=10,
        )
        logger.info("Git commit: {}", commit_msg)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Git commit failed (change still applied): {}", exc)

    # 4. Re-index in ChromaDB
    if _vector_store is not None:
        try:
            _vector_store.index_directory(
                "dayzee_docs",
                str(target.parent),
                glob_pattern=target.name,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Re-index after self-edit failed: {}", exc)

    # 5. Log in self-model
    if _self_model is not None:
        try:
            _self_model.log_improvement(
                change=f"Modified {file_path}: {reasoning[:60]}",
                outcome="applied",
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Self-model log failed: {}", exc)

    return (
        f"✓ Self-edit applied to {file_path}\n"
        f"  Backup: {backup_path.name}\n"
        f"  Commit: {commit_msg}\n"
        f"  Reasoning: {reasoning}"
    )


# ---------------------------------------------------------------------------
# Rollback tool
# ---------------------------------------------------------------------------

@tool(
    description=(
        "Revert a file to a previous git version. Shows the last 5 commits "
        "that touched the file, then reverts to the specified commit. "
        "Use this to undo a self-modification that didn't work well."
    ),
    tier=Tier.HIGH,
    parameters={
        "file_path": {
            "type": "string",
            "description": "Relative path to the file to revert (e.g. 'core/brain.py')",
        },
        "commit_hash": {
            "type": "string",
            "description": "Git commit hash to revert to (use 'list' to see recent commits first)",
        },
    },
)
def git_rollback(file_path: str, commit_hash: str = "list") -> str:
    """Revert a file to a previous git version.

    If ``commit_hash`` is ``'list'``, shows the last 5 commits that
    touched the file instead of reverting.

    Args:
        file_path:   Relative path from project root.
        commit_hash: The commit to revert to, or ``'list'`` to show history.

    Returns:
        Success message or commit history listing.
    """
    if _project_root is None:
        return "Error: Project root not set."

    target = _project_root / file_path
    if not target.is_file():
        return f"Error: File not found: {file_path}"

    if commit_hash == "list":
        # Show recent commits for this file
        try:
            result = subprocess.run(
                ["git", "log", "--oneline", "-5", "--", str(target)],
                cwd=str(_project_root),
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode != 0:
                return f"Error: git log failed: {result.stderr.strip()}"
            if not result.stdout.strip():
                return f"No git history found for {file_path}"
            return f"Recent commits for {file_path}:\n{result.stdout}"
        except Exception as exc:  # noqa: BLE001
            return f"Error running git log: {exc}"

    # Revert the file to the specified commit
    try:
        # Backup first
        backup_dir = _project_root / "data" / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_name = file_path.replace("/", "_").replace("\\", "_")
        backup_path = backup_dir / f"{safe_name}.{timestamp}.pre-rollback.bak"
        shutil.copy2(target, backup_path)

        result = subprocess.run(
            ["git", "checkout", commit_hash, "--", str(target)],
            cwd=str(_project_root),
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            return f"Error: git checkout failed: {result.stderr.strip()}"

        # Stage and commit the rollback
        subprocess.run(
            ["git", "add", str(target)],
            cwd=str(_project_root),
            capture_output=True,
            timeout=10,
        )
        subprocess.run(
            ["git", "commit", "-m", f"rollback({file_path}): reverted to {commit_hash[:8]}"],
            cwd=str(_project_root),
            capture_output=True,
            timeout=10,
        )

        return (
            f"✓ Reverted {file_path} to commit {commit_hash[:8]}\n"
            f"  Pre-rollback backup: {backup_path.name}"
        )
    except Exception as exc:  # noqa: BLE001
        return f"Error during rollback: {exc}"
