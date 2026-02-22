"""
tools/clipboard.py -- Clipboard read and write.

Tools provided:
    read_clipboard  (Tier.LOW)    -- Read the current clipboard text.
    write_clipboard (Tier.MEDIUM) -- Write text to the clipboard.

Dependencies:
    pyperclip  (pip install pyperclip)
"""

from __future__ import annotations

from tools.registry import Tier, tool


@tool(
    description=(
        "Read the current text content from the system clipboard. "
        "Returns the clipboard text, or a message if the clipboard is empty or non-text."
    ),
    tier=Tier.LOW,
)
def read_clipboard() -> str:
    """Read and return the current clipboard text content.

    Returns:
        The clipboard text, or a descriptive message if empty/unavailable.
    """
    try:
        import pyperclip
    except ImportError:
        return "Error: pyperclip is not installed. Run: pip install pyperclip"

    try:
        text = pyperclip.paste()
        if not text:
            return "(clipboard is empty)"
        # Truncate very long clipboard content
        if len(text) > 10_000:
            return text[:10_000] + f"\n\n... (truncated, {len(text)} chars total)"
        return text
    except Exception as exc:
        return f"Error reading clipboard: {exc}"


@tool(
    description=(
        "Write text to the system clipboard. "
        "The text will be available for pasting in any application."
    ),
    tier=Tier.MEDIUM,
    parameters={
        "type": "object",
        "properties": {
            "text": {
                "type": "string",
                "description": "The text to copy to the clipboard.",
            },
        },
        "required": ["text"],
    },
)
def write_clipboard(text: str) -> str:
    """Copy text to the system clipboard.

    Args:
        text: The text to place on the clipboard.

    Returns:
        Confirmation message with the number of characters copied.
    """
    try:
        import pyperclip
    except ImportError:
        return "Error: pyperclip is not installed. Run: pip install pyperclip"

    try:
        pyperclip.copy(text)
        return f"Copied {len(text)} characters to clipboard."
    except Exception as exc:
        return f"Error writing to clipboard: {exc}"
