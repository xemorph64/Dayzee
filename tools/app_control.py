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

import os
import subprocess
import time

from tools.registry import Tier, tool

# Well-known app names → executable mapping
_APP_ALIASES: dict[str, str] = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "explorer": "explorer.exe",
    "paint": "mspaint.exe",
    "chrome": "chrome",
    "firefox": "firefox",
    "spotify": "spotify",
    "vscode": "code",
    "code": "code",
    "terminal": "wt.exe",
}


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
    target = _APP_ALIASES.get(app_name.lower().strip(), app_name)

    try:
        # Use os.startfile for Windows — it handles .exe, URLs, and registered apps
        if os.name == "nt":
            os.startfile(target)  # noqa: S606
        else:
            subprocess.Popen([target])  # noqa: S603
        return f"Launched '{app_name}' (resolved to '{target}')."
    except FileNotFoundError:
        return f"Error: application '{app_name}' not found. Tried: '{target}'."
    except OSError as exc:
        return f"Error launching '{app_name}': {exc}"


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
    try:
        import psutil
    except ImportError:
        return "Error: psutil is not installed. Run: pip install psutil"

    name = process_name.strip()
    if not name.endswith(".exe"):
        name += ".exe"

    targets = [p for p in psutil.process_iter(["name"]) if p.info["name"] and p.info["name"].lower() == name.lower()]

    if not targets:
        return f"No running process found matching '{process_name}'."

    closed = 0
    for proc in targets:
        try:
            proc.terminate()   # SIGTERM
        except psutil.NoSuchProcess:
            continue

    # Wait up to 5 seconds for graceful exit
    gone, alive = psutil.wait_procs(targets, timeout=5)
    closed += len(gone)

    # Force-kill any survivors
    for proc in alive:
        try:
            proc.kill()
            closed += 1
        except psutil.NoSuchProcess:
            closed += 1

    return f"Closed {closed} instance(s) of '{process_name}'."
