"""
tools/app_control.py — Open and close Windows applications.

Tools provided:
    open_app  (Tier.HIGH) — Launch an application by name or executable path.
    close_app (Tier.HIGH) — Close a running application by name.

Security:
    Both tools are Tier.HIGH — require PIN confirmation before execution.
    Application launch is the gateway to system control; never downgrade this tier.

Implementation:
    Phase 1: subprocess.Popen for launching, psutil for process listing/termination.
    Phase 3: pywinauto for richer window interaction.
"""

from __future__ import annotations

from tools.registry import Tier, tool


@tool(
    description=(
        "Open an application by name or executable path on Windows. "
        "Examples: 'notepad', 'chrome', 'C:/Program Files/App/app.exe'."
    ),
    tier=Tier.HIGH,
)
def open_app(app_name: str) -> str:
    """Launch a Windows application by name or path.

    Attempts to find and launch the application using the Windows 'start'
    command. Falls back to direct subprocess launch if that fails.

    Args:
        app_name: Application name (e.g., 'notepad') or full exe path.

    Returns:
        A success string with the launched process name, or an error string.
    """
    raise NotImplementedError


@tool(
    description=(
        "Close a running Windows application by process name. "
        "Example: 'notepad.exe'. Sends a graceful termination signal first, "
        "then force-kills after 5 seconds if the app does not close."
    ),
    tier=Tier.HIGH,
)
def close_app(process_name: str) -> str:
    """Gracefully close then force-kill a process by name.

    Args:
        process_name: The process executable name, e.g. 'notepad.exe'.
            The '.exe' suffix is optional.

    Returns:
        A success string, or an error if the process was not found.
    """
    raise NotImplementedError
