"""
tools/window_manager.py -- Window listing, focusing, and manipulation.

Tools provided:
    list_windows   (Tier.LOW)    -- List all visible top-level windows.
    focus_window   (Tier.MEDIUM) -- Bring a window to the foreground by title.
    resize_window  (Tier.MEDIUM) -- Move / resize a window by title.
    minimize_window (Tier.MEDIUM) -- Minimize a window by title.
    maximize_window (Tier.MEDIUM) -- Maximize a window by title.

Dependencies:
    pywinauto  (pip install pywinauto)
"""

from __future__ import annotations

import ctypes
import re
from typing import Optional

from loguru import logger

from tools.registry import Tier, tool


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _find_windows(title_pattern: str) -> list[dict]:
    """Find windows whose title matches *title_pattern* (case-insensitive substring).

    Args:
        title_pattern: Substring or regex to match against window titles.

    Returns:
        List of dicts with keys: hwnd, title, pid.
    """
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    results: list[dict] = []

    def _enum_cb(hwnd: int, _lp: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        try:
            if re.search(title_pattern, title, re.IGNORECASE):
                # Get PID
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                results.append({"hwnd": hwnd, "title": title, "pid": pid.value})
        except re.error:
            # Fall back to simple substring if regex is invalid
            if title_pattern.lower() in title.lower():
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                results.append({"hwnd": hwnd, "title": title, "pid": pid.value})
        return True

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_int, ctypes.POINTER(ctypes.c_int))
    user32.EnumWindows(WNDENUMPROC(_enum_cb), 0)
    return results


def _get_all_visible_windows() -> list[dict]:
    """Return all visible top-level windows with non-empty titles.

    Returns:
        List of dicts with keys: hwnd, title, pid.
    """
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    results: list[dict] = []

    def _enum_cb(hwnd: int, _lp: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        if title.strip():
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            results.append({"hwnd": hwnd, "title": title, "pid": pid.value})
        return True

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_int, ctypes.POINTER(ctypes.c_int))
    user32.EnumWindows(WNDENUMPROC(_enum_cb), 0)
    return results


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

@tool(
    description=(
        "List all visible windows on the desktop. "
        "Returns window titles and process IDs. "
        "Useful for finding which applications are open."
    ),
    tier=Tier.LOW,
)
def list_windows() -> str:
    """List all visible top-level windows.

    Returns:
        Formatted string listing each visible window's title and PID.
    """
    try:
        windows = _get_all_visible_windows()
    except Exception as exc:
        return f"Error listing windows: {exc}"

    if not windows:
        return "No visible windows found."

    lines = [f"Found {len(windows)} visible window(s):\n"]
    for idx, w in enumerate(windows, 1):
        lines.append(f"  {idx}. [{w['pid']}] {w['title']}")

    return "\n".join(lines)


@tool(
    description=(
        "Bring a window to the foreground by title. "
        "Provide a substring or regex pattern to match the window title. "
        "Example: 'notepad' will match 'Untitled - Notepad'."
    ),
    tier=Tier.MEDIUM,
    parameters={
        "type": "object",
        "properties": {
            "title_pattern": {
                "type": "string",
                "description": "Substring or regex to match window title (case-insensitive).",
            },
        },
        "required": ["title_pattern"],
    },
)
def focus_window(title_pattern: str) -> str:
    """Find a window by title pattern and bring it to the foreground.

    Args:
        title_pattern: Substring or regex to match against window titles.

    Returns:
        Success message with the focused window's title, or error string.
    """
    try:
        matches = _find_windows(title_pattern)
    except Exception as exc:
        return f"Error searching for window: {exc}"

    if not matches:
        return f"No visible window matching '{title_pattern}' found."

    target = matches[0]
    hwnd = target["hwnd"]

    try:
        user32 = ctypes.windll.user32
        # Restore if minimized
        SW_RESTORE = 9
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)
        return f"Focused window: '{target['title']}' (PID {target['pid']})"
    except Exception as exc:
        return f"Error focusing window: {exc}"


@tool(
    description=(
        "Move and/or resize a window by title. "
        "Provide position (x, y) and/or size (width, height). "
        "Omit any parameter to leave it unchanged."
    ),
    tier=Tier.MEDIUM,
    parameters={
        "type": "object",
        "properties": {
            "title_pattern": {
                "type": "string",
                "description": "Substring or regex to match window title.",
            },
            "x": {"type": "integer", "description": "New X position (pixels from left)."},
            "y": {"type": "integer", "description": "New Y position (pixels from top)."},
            "width": {"type": "integer", "description": "New width in pixels."},
            "height": {"type": "integer", "description": "New height in pixels."},
        },
        "required": ["title_pattern"],
    },
)
def resize_window(
    title_pattern: str,
    x: Optional[int] = None,
    y: Optional[int] = None,
    width: Optional[int] = None,
    height: Optional[int] = None,
) -> str:
    """Move and/or resize a window.

    Args:
        title_pattern: Substring or regex for window title matching.
        x:      New X position. None = keep current.
        y:      New Y position. None = keep current.
        width:  New width. None = keep current.
        height: New height. None = keep current.

    Returns:
        Success message or error string.
    """
    try:
        matches = _find_windows(title_pattern)
    except Exception as exc:
        return f"Error searching for window: {exc}"

    if not matches:
        return f"No visible window matching '{title_pattern}' found."

    target = matches[0]
    hwnd = target["hwnd"]

    try:
        user32 = ctypes.windll.user32

        # Get current position/size
        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                        ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        rect = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))

        new_x = x if x is not None else rect.left
        new_y = y if y is not None else rect.top
        new_w = width if width is not None else (rect.right - rect.left)
        new_h = height if height is not None else (rect.bottom - rect.top)

        user32.MoveWindow(hwnd, new_x, new_y, new_w, new_h, True)
        return (
            f"Moved/resized '{target['title']}' to "
            f"pos=({new_x},{new_y}) size={new_w}x{new_h}"
        )
    except Exception as exc:
        return f"Error resizing window: {exc}"


@tool(
    description="Minimize a window by title pattern.",
    tier=Tier.MEDIUM,
    parameters={
        "type": "object",
        "properties": {
            "title_pattern": {
                "type": "string",
                "description": "Substring or regex to match window title.",
            },
        },
        "required": ["title_pattern"],
    },
)
def minimize_window(title_pattern: str) -> str:
    """Minimize a window matching the title pattern.

    Args:
        title_pattern: Substring or regex for window title matching.

    Returns:
        Success message or error string.
    """
    try:
        matches = _find_windows(title_pattern)
    except Exception as exc:
        return f"Error searching for window: {exc}"

    if not matches:
        return f"No visible window matching '{title_pattern}' found."

    target = matches[0]
    try:
        SW_MINIMIZE = 6
        ctypes.windll.user32.ShowWindow(target["hwnd"], SW_MINIMIZE)
        return f"Minimized: '{target['title']}'"
    except Exception as exc:
        return f"Error minimizing window: {exc}"


@tool(
    description="Maximize a window by title pattern.",
    tier=Tier.MEDIUM,
    parameters={
        "type": "object",
        "properties": {
            "title_pattern": {
                "type": "string",
                "description": "Substring or regex to match window title.",
            },
        },
        "required": ["title_pattern"],
    },
)
def maximize_window(title_pattern: str) -> str:
    """Maximize a window matching the title pattern.

    Args:
        title_pattern: Substring or regex for window title matching.

    Returns:
        Success message or error string.
    """
    try:
        matches = _find_windows(title_pattern)
    except Exception as exc:
        return f"Error searching for window: {exc}"

    if not matches:
        return f"No visible window matching '{title_pattern}' found."

    target = matches[0]
    try:
        SW_MAXIMIZE = 3
        ctypes.windll.user32.ShowWindow(target["hwnd"], SW_MAXIMIZE)
        return f"Maximized: '{target['title']}'"
    except Exception as exc:
        return f"Error maximizing window: {exc}"
