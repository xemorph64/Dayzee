"""
tools/notifications.py -- Windows toast notifications.

Tools provided:
    send_notification (Tier.MEDIUM) -- Display a Windows toast notification.
    set_timer         (Tier.MEDIUM) -- Set a timer that fires a notification after N seconds.

Dependencies:
    Windows 10/11 (uses ctypes + PowerShell for toast notifications).
"""

from __future__ import annotations

import subprocess
import threading
import time
from typing import Optional

from loguru import logger

from tools.registry import Tier, tool


def _show_toast(title: str, message: str) -> bool:
    """Display a Windows toast notification using PowerShell.

    Args:
        title:   Notification title.
        message: Notification body text.

    Returns:
        True if the notification was sent successfully.
    """
    # Escape single quotes for PowerShell
    title_escaped = title.replace("'", "''")
    message_escaped = message.replace("'", "''")

    ps_script = f"""
    [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
    $template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
    $textNodes = $template.GetElementsByTagName('text')
    $textNodes.Item(0).AppendChild($template.CreateTextNode('{title_escaped}')) > $null
    $textNodes.Item(1).AppendChild($template.CreateTextNode('{message_escaped}')) > $null
    $toast = [Windows.UI.Notifications.ToastNotification]::new($template)
    [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('Dayzee').Show($toast)
    """

    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return result.returncode == 0
    except Exception as exc:
        logger.warning("Toast notification failed: {}", exc)
        return False


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

@tool(
    description=(
        "Display a Windows toast notification with a title and message. "
        "Appears in the system notification area. "
        "Example: send_notification('Reminder', 'Meeting in 5 minutes')"
    ),
    tier=Tier.MEDIUM,
    parameters={
        "type": "object",
        "properties": {
            "title": {
                "type": "string",
                "description": "Notification title.",
            },
            "message": {
                "type": "string",
                "description": "Notification body text.",
            },
        },
        "required": ["title", "message"],
    },
)
def send_notification(title: str, message: str) -> str:
    """Display a Windows toast notification.

    Args:
        title:   Notification title.
        message: Notification body text.

    Returns:
        Confirmation or error message.
    """
    try:
        success = _show_toast(title, message)
        if success:
            return f"Notification sent: '{title}'"
        return "Notification may have been sent (PowerShell exited, check system tray)."
    except Exception as exc:
        return f"Error sending notification: {exc}"


@tool(
    description=(
        "Set a timer that fires a notification after the specified number of seconds. "
        "Runs in the background. "
        "Example: set_timer(300, 'Break time!') sets a 5-minute timer."
    ),
    tier=Tier.MEDIUM,
    parameters={
        "type": "object",
        "properties": {
            "seconds": {
                "type": "integer",
                "description": "Timer duration in seconds.",
            },
            "message": {
                "type": "string",
                "description": "Message to show when timer fires (default: 'Timer expired!').",
            },
            "title": {
                "type": "string",
                "description": "Notification title (default: 'Dayzee Timer').",
            },
        },
        "required": ["seconds"],
    },
)
def set_timer(
    seconds: int,
    message: str = "Timer expired!",
    title: str = "Dayzee Timer",
) -> str:
    """Set a background timer that fires a toast notification.

    Args:
        seconds: Duration in seconds.
        message: Message to display when timer fires.
        title:   Notification title.

    Returns:
        Confirmation that the timer was set.
    """
    if seconds <= 0:
        return "Error: timer duration must be positive."
    if seconds > 86400:  # 24 hours max
        return "Error: timer duration cannot exceed 24 hours (86400 seconds)."

    def _timer_fn():
        time.sleep(seconds)
        _show_toast(title, message)
        logger.info("Timer fired after {}s: {}", seconds, message)

    thread = threading.Thread(target=_timer_fn, daemon=True, name=f"dayzee-timer-{seconds}s")
    thread.start()

    # Format duration nicely
    if seconds >= 3600:
        h, rem = divmod(seconds, 3600)
        m, s = divmod(rem, 60)
        duration = f"{h}h {m}m {s}s"
    elif seconds >= 60:
        m, s = divmod(seconds, 60)
        duration = f"{m}m {s}s"
    else:
        duration = f"{seconds}s"

    return f"Timer set for {duration}. You'll get a notification: '{message}'"
