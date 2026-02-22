"""
tools/keyboard_mouse.py -- Keyboard typing, hotkeys, and mouse automation.

Tools provided:
    type_text      (Tier.HIGH)     -- Type text at the current cursor position.
    press_hotkey   (Tier.HIGH)     -- Press a keyboard shortcut (e.g., ctrl+s).
    click_at       (Tier.HIGH)     -- Click the mouse at a screen position.
    get_mouse_pos  (Tier.LOW)      -- Return the current mouse position.
    scroll         (Tier.MEDIUM)   -- Scroll the mouse wheel up or down.

Dependencies:
    pyautogui  (pip install pyautogui)

Security:
    Typing and clicking are HIGH tier -- they control the user's input devices
    and can cause unintended actions. Mouse position reading is LOW (read-only).
"""

from __future__ import annotations

from typing import Optional

from tools.registry import Tier, tool


@tool(
    description=(
        "Type text at the current cursor position using keyboard simulation. "
        "Useful for filling in forms, typing into applications, etc. "
        "Provide an interval (seconds between keystrokes) for natural typing speed."
    ),
    tier=Tier.HIGH,
    parameters={
        "type": "object",
        "properties": {
            "text": {
                "type": "string",
                "description": "The text to type.",
            },
            "interval": {
                "type": "number",
                "description": "Seconds between each keystroke (default: 0.02).",
            },
        },
        "required": ["text"],
    },
)
def type_text(text: str, interval: float = 0.02) -> str:
    """Type text at the current cursor position via keyboard simulation.

    Args:
        text:     The text to type out.
        interval: Delay between keystrokes in seconds. Default 0.02.

    Returns:
        Confirmation message with character count.
    """
    try:
        import pyautogui
    except ImportError:
        return "Error: pyautogui is not installed. Run: pip install pyautogui"

    try:
        pyautogui.typewrite(text, interval=interval) if text.isascii() else pyautogui.write(text)
        return f"Typed {len(text)} characters."
    except Exception as exc:
        return f"Error typing text: {exc}"


@tool(
    description=(
        "Press a keyboard shortcut or key combination. "
        "Examples: 'ctrl+s' (save), 'alt+f4' (close window), 'ctrl+shift+esc' (task manager), "
        "'enter', 'tab', 'escape', 'f5'. Separate keys with '+'."
    ),
    tier=Tier.HIGH,
    parameters={
        "type": "object",
        "properties": {
            "keys": {
                "type": "string",
                "description": "Key combo separated by '+'. Examples: 'ctrl+s', 'alt+tab', 'enter'.",
            },
        },
        "required": ["keys"],
    },
)
def press_hotkey(keys: str) -> str:
    """Press a keyboard shortcut.

    Args:
        keys: Key combination as a '+'-separated string, e.g. 'ctrl+s'.

    Returns:
        Confirmation message or error string.
    """
    try:
        import pyautogui
    except ImportError:
        return "Error: pyautogui is not installed. Run: pip install pyautogui"

    try:
        key_list = [k.strip().lower() for k in keys.split("+")]
        pyautogui.hotkey(*key_list)
        return f"Pressed: {' + '.join(key_list)}"
    except Exception as exc:
        return f"Error pressing hotkey '{keys}': {exc}"


@tool(
    description=(
        "Click the mouse at a specific screen position. "
        "Provide x and y pixel coordinates. "
        "Optionally specify button ('left', 'right', 'middle') and click count."
    ),
    tier=Tier.HIGH,
    parameters={
        "type": "object",
        "properties": {
            "x": {"type": "integer", "description": "X coordinate (pixels from left edge)."},
            "y": {"type": "integer", "description": "Y coordinate (pixels from top edge)."},
            "button": {
                "type": "string",
                "description": "Mouse button: 'left' (default), 'right', or 'middle'.",
            },
            "clicks": {"type": "integer", "description": "Number of clicks (default: 1)."},
        },
        "required": ["x", "y"],
    },
)
def click_at(
    x: int,
    y: int,
    button: str = "left",
    clicks: int = 1,
) -> str:
    """Click the mouse at screen coordinates.

    Args:
        x:       X pixel position.
        y:       Y pixel position.
        button:  'left', 'right', or 'middle'. Default 'left'.
        clicks:  Number of clicks. Default 1.

    Returns:
        Confirmation message or error string.
    """
    try:
        import pyautogui
    except ImportError:
        return "Error: pyautogui is not installed. Run: pip install pyautogui"

    try:
        pyautogui.click(x=x, y=y, button=button, clicks=clicks)
        return f"Clicked {button} button {clicks}x at ({x}, {y})."
    except Exception as exc:
        return f"Error clicking at ({x}, {y}): {exc}"


@tool(
    description=(
        "Get the current mouse cursor position on screen. "
        "Returns the x, y pixel coordinates."
    ),
    tier=Tier.LOW,
)
def get_mouse_pos() -> str:
    """Return the current mouse cursor position.

    Returns:
        String with x, y coordinates.
    """
    try:
        import pyautogui
    except ImportError:
        return "Error: pyautogui is not installed. Run: pip install pyautogui"

    try:
        pos = pyautogui.position()
        return f"Mouse position: ({pos.x}, {pos.y})"
    except Exception as exc:
        return f"Error getting mouse position: {exc}"


@tool(
    description=(
        "Scroll the mouse wheel up or down. "
        "Positive amounts scroll up, negative scroll down. "
        "Optionally provide x, y coordinates to scroll at a specific position."
    ),
    tier=Tier.MEDIUM,
    parameters={
        "type": "object",
        "properties": {
            "amount": {
                "type": "integer",
                "description": "Scroll amount. Positive = up, negative = down. Each unit is ~3 lines.",
            },
            "x": {"type": "integer", "description": "Optional X position to scroll at."},
            "y": {"type": "integer", "description": "Optional Y position to scroll at."},
        },
        "required": ["amount"],
    },
)
def scroll(
    amount: int,
    x: Optional[int] = None,
    y: Optional[int] = None,
) -> str:
    """Scroll the mouse wheel.

    Args:
        amount: Scroll clicks. Positive = up, negative = down.
        x:      Optional X position to move cursor to first.
        y:      Optional Y position to move cursor to first.

    Returns:
        Confirmation message or error string.
    """
    try:
        import pyautogui
    except ImportError:
        return "Error: pyautogui is not installed. Run: pip install pyautogui"

    try:
        pyautogui.scroll(amount, x=x, y=y)
        direction = "up" if amount > 0 else "down"
        return f"Scrolled {direction} {abs(amount)} clicks."
    except Exception as exc:
        return f"Error scrolling: {exc}"
