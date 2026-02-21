"""
interfaces/cli.py — Rich-based terminal UI for Dayzee.

Provides:
  - An interactive REPL loop with streaming token output.
  - Formatted assistant responses with 'rich' markdown rendering.
  - Built-in slash commands: /help, /history, /clear, /quit.
  - Visual indicators for thinking mode (when Qwen3 /think is active).

Usage:
    from interfaces.cli import CLI
    from core.config import load_config
    from core.brain import Brain
    from core.orchestrator import Orchestrator

    cfg = load_config()
    brain = Brain(cfg)
    orch = Orchestrator(cfg, brain)
    cli = CLI(cfg, orch)
    cli.run()
"""

from __future__ import annotations

from typing import Generator

from loguru import logger

from core.config import DayzeeConfig
from core.orchestrator import Orchestrator


# Dayzee's terminal art / greeting
BANNER = r"""
  ██████╗  █████╗ ██╗   ██╗███████╗███████╗███████╗
  ██╔══██╗██╔══██╗╚██╗ ██╔╝╚════██║██╔════╝██╔════╝
  ██║  ██║███████║ ╚████╔╝      ██╔╝█████╗  █████╗  
  ██║  ██║██╔══██║  ╚██╔╝      ██╔╝ ██╔══╝  ██╔══╝  
  ██████╔╝██║  ██║   ██║       ██║  ███████╗███████╗
  ╚═════╝ ╚═╝  ╚═╝   ╚═╝       ╚═╝  ╚══════╝╚══════╝
"""

SLASH_COMMANDS = {
    "/help":    "Show this help message.",
    "/history": "Display recent conversation history.",
    "/clear":   "Clear the terminal screen.",
    "/debug":   "Toggle debug logging output.",
    "/quit":    "Exit Dayzee.",
}


class CLI:
    """Interactive terminal interface for Dayzee.

    Attributes:
        config:        Root DayzeeConfig.
        orchestrator:  Orchestrator instance to send messages to.
        _debug:        Whether debug output is currently enabled.
    """

    def __init__(self, config: DayzeeConfig, orchestrator: Orchestrator) -> None:
        """Initialise the CLI.

        Args:
            config:        Loaded DayzeeConfig.
            orchestrator:  Initialised Orchestrator to handle user input.
        """
        self.config = config
        self.orchestrator = orchestrator
        self._debug = config.debug

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def run(self) -> None:
        """Start the interactive REPL. Blocks until the user exits.

        Renders the banner, then enters the input loop. Each user message
        is dispatched to the Orchestrator; the response streams to the
        terminal in real time.
        """
        raise NotImplementedError

    def stream_response(self, tokens: Generator[str, None, None]) -> None:
        """Print streaming tokens to the terminal as they arrive.

        Renders markdown formatting (code blocks, bold, etc.) using Rich's
        live display. Shows a spinner while waiting for the first token.

        Args:
            tokens: Generator yielding string tokens from the Orchestrator.
        """
        raise NotImplementedError

    def print_system(self, message: str) -> None:
        """Print a system/status message in a visually distinct style.

        Args:
            message: The status message to display.
        """
        raise NotImplementedError

    def confirm(self, prompt: str) -> bool:
        """Ask the user a yes/no confirmation question.

        Used by the security layer before executing MEDIUM+ tier tools.

        Args:
            prompt: The confirmation question to display.

        Returns:
            True if the user confirmed (y/yes/enter), False otherwise.
        """
        raise NotImplementedError

    def prompt_pin(self) -> str:
        """Securely prompt the user for a PIN without echoing input.

        Returns:
            The entered PIN string.
        """
        raise NotImplementedError

    # ------------------------------------------------------------------
    # Internal: slash command handlers
    # ------------------------------------------------------------------

    def _handle_slash_command(self, command: str) -> bool:
        """Process a slash command entered by the user.

        Args:
            command: The raw input string starting with '/'.

        Returns:
            True if a command was handled, False if the command is unknown.
        """
        raise NotImplementedError

    def _print_help(self) -> None:
        """Print the help table of slash commands."""
        raise NotImplementedError
