"""
tools/media_control.py -- Windows media key simulation and volume control.

Tools provided:
    media_play_pause  (Tier.MEDIUM) -- Toggle play/pause for the active media player.
    media_next        (Tier.MEDIUM) -- Skip to next track.
    media_previous    (Tier.MEDIUM) -- Go to previous track.
    set_volume        (Tier.MEDIUM) -- Set system master volume (0-100).
    get_volume        (Tier.LOW)    -- Get current system master volume.
    mute_toggle       (Tier.MEDIUM) -- Toggle system mute on/off.

Dependencies:
    pyautogui  (pip install pyautogui)   -- for media key simulation
    ctypes     (stdlib)                  -- for volume control via Windows API
"""

from __future__ import annotations

import ctypes
from typing import Optional
            
from tools.registry import Tier, tool


# ---------------------------------------------------------------------------
# Volume control via Windows Core Audio API (COM)
# ---------------------------------------------------------------------------

def _get_volume_interface():
    """Get the Windows IAudioEndpointVolume COM interface.

    Returns:
        A tuple of (interface, is_available). If not available,
        interface is None.
    """
    try:
        from ctypes import POINTER, cast
        import comtypes
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        volume = cast(interface, POINTER(IAudioEndpointVolume))
        return volume, True
    except ImportError:
        return None, False
    except Exception:
        return None, False


# ---------------------------------------------------------------------------
# Media transport tools
# ---------------------------------------------------------------------------

@tool(
    description="Toggle play/pause for the currently active media player (Spotify, YouTube, etc.).",
    tier=Tier.MEDIUM,
)
def media_play_pause() -> str:
    """Send a media play/pause key press.

    Returns:
        Confirmation message.
    """
    try:
        import pyautogui
    except ImportError:
        return "Error: pyautogui is not installed. Run: pip install pyautogui"

    try:
        pyautogui.press("playpause")
        return "Toggled play/pause."
    except Exception as exc:
        return f"Error toggling play/pause: {exc}"


@tool(
    description="Skip to the next media track.",
    tier=Tier.MEDIUM,
)
def media_next() -> str:
    """Send a media next-track key press.

    Returns:
        Confirmation message.
    """
    try:
        import pyautogui
    except ImportError:
        return "Error: pyautogui is not installed. Run: pip install pyautogui"

    try:
        pyautogui.press("nexttrack")
        return "Skipped to next track."
    except Exception as exc:
        return f"Error skipping track: {exc}"


@tool(
    description="Go to the previous media track.",
    tier=Tier.MEDIUM,
)
def media_previous() -> str:
    """Send a media previous-track key press.

    Returns:
        Confirmation message.
    """
    try:
        import pyautogui
    except ImportError:
        return "Error: pyautogui is not installed. Run: pip install pyautogui"

    try:
        pyautogui.press("prevtrack")
        return "Went to previous track."
    except Exception as exc:
        return f"Error going to previous track: {exc}"


# ---------------------------------------------------------------------------
# Volume control tools
# ---------------------------------------------------------------------------

@tool(
    description=(
        "Set the system master volume to a value between 0 and 100. "
        "Example: set_volume(50) sets volume to 50%."
    ),
    tier=Tier.MEDIUM,
    parameters={
        "type": "object",
        "properties": {
            "level": {
                "type": "integer",
                "description": "Volume level 0-100.",
            },
        },
        "required": ["level"],
    },
)
def set_volume(level: int) -> str:
    """Set the system master volume.

    Args:
        level: Volume level from 0 (silent) to 100 (max).

    Returns:
        Confirmation message or error.
    """
    level = max(0, min(100, level))

    # Try pycaw first for precise control
    vol, available = _get_volume_interface()
    if available and vol is not None:
        try:
            vol.SetMasterVolumeLevelScalar(level / 100.0, None)
            return f"Volume set to {level}%."
        except Exception:
            pass  # Fall through to key simulation

    # Fallback: use volume keys to approximate
    try:
        import pyautogui
        # Volume keys change by ~2% per press. This is approximate.
        # First mute, then press volumeup N times
        # This is imprecise, so we inform the user
        pyautogui.press("volumemute")  # unmute if muted
        pyautogui.press("volumemute")
        presses = level // 2
        for _ in range(50):  # First go to 0
            pyautogui.press("volumedown")
        for _ in range(presses):
            pyautogui.press("volumeup")
        return f"Volume set to approximately {level}% (key simulation, install pycaw for precise control)."
    except ImportError:
        return "Error: neither pycaw nor pyautogui are installed."
    except Exception as exc:
        return f"Error setting volume: {exc}"


@tool(
    description="Get the current system master volume level (0-100%).",
    tier=Tier.LOW,
)
def get_volume() -> str:
    """Return the current system master volume.

    Returns:
        Volume level as a string, or error/fallback message.
    """
    vol, available = _get_volume_interface()
    if available and vol is not None:
        try:
            level = vol.GetMasterVolumeLevelScalar()
            muted = vol.GetMute()
            mute_str = " (MUTED)" if muted else ""
            return f"Volume: {int(level * 100)}%{mute_str}"
        except Exception as exc:
            return f"Error reading volume: {exc}"

    return "Volume level unavailable (install pycaw for volume reading: pip install pycaw)."


@tool(
    description="Toggle the system mute on or off.",
    tier=Tier.MEDIUM,
)
def mute_toggle() -> str:
    """Toggle system mute.

    Returns:
        Confirmation message.
    """
    vol, available = _get_volume_interface()
    if available and vol is not None:
        try:
            current = vol.GetMute()
            vol.SetMute(not current, None)
            state = "muted" if not current else "unmuted"
            return f"System {state}."
        except Exception:
            pass

    # Fallback to key simulation
    try:
        import pyautogui
        pyautogui.press("volumemute")
        return "Toggled mute (key simulation)."
    except ImportError:
        return "Error: neither pycaw nor pyautogui are installed."
    except Exception as exc:
        return f"Error toggling mute: {exc}"
