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

import getpass
import os
import sys
from typing import Generator

from loguru import logger
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table
from rich.text import Text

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
    "/help":     "Show this help message.",
    "/history":  "Display recent conversation history.",
    "/remember": "Save a note to long-term memory.  Usage: /remember <text>",
    "/recall":   "Search long-term memory.  Usage: /recall <query>",
    "/project":  "Show detected project context (stack, sessions, issues).",
    "/clear":    "Clear the terminal screen.",
    "/debug":    "Toggle debug logging output.",
    "/quit":     "Exit Dayzee.",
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
        self._console = Console(highlight=False)
        self._vector_store = None  # Set after bootstrap via set_vector_store()
        self._project_context = None  # Set after bootstrap via set_project_context()

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def run(self) -> None:
        """Start the interactive REPL. Blocks until the user exits.

        Renders the banner, then enters the input loop. Each user message
        is dispatched to the Orchestrator; the response streams to the
        terminal in real time.
        """
        self._console.print(Text(BANNER, style="bold cyan"))
        self._console.print(
            "[dim]Type [bold]/help[/bold] for commands, [bold]/quit[/bold] to exit.[/dim]\n"
        )

        while True:
            try:
                user_input = Prompt.ask("[bold green]you[/bold green]")
            except (EOFError, KeyboardInterrupt):
                self._console.print("\n[dim]Bye![/dim]")
                break

            user_input = user_input.strip()
            if not user_input:
                continue

            # Slash commands
            if user_input.startswith("/"):
                handled = self._handle_slash_command(user_input)
                if not handled:
                    self._console.print(f"[red]Unknown command: {user_input}. Try /help.[/red]")
                continue

            # Normal message — stream the response
            self._console.print("[bold blue]🤖 dayzee[/bold blue]", end=" ")
            try:
                tokens = self.orchestrator.run(user_input)
                self.stream_response(tokens)
            except Exception as exc:  # noqa: BLE001
                self._console.print(f"[red]Error: {exc}[/red]")
                logger.exception("Unhandled error in CLI run loop")
            self._console.print()

    def stream_response(self, tokens: Generator[str, None, None]) -> None:
        """Print streaming tokens to the terminal as they arrive.

        Renders markdown formatting (code blocks, bold, etc.) using Rich's
        live display. Shows a spinner while waiting for the first token.

        Args:
            tokens: Generator yielding string tokens from the Orchestrator.
        """
        buffer = ""
        for token in tokens:
            buffer += token
            self._console.print(token, end="", markup=False)
        # Flush any remaining content
        sys.stdout.flush()

    def print_system(self, message: str) -> None:
        """Print a system/status message in a visually distinct style.

        Args:
            message: The status message to display.
        """
        self._console.print(f"[dim italic]{message}[/dim italic]")

    def confirm(self, prompt: str) -> bool:
        """Ask the user a yes/no confirmation question.

        Used by the security layer before executing MEDIUM+ tier tools.

        Args:
            prompt: The confirmation question to display.

        Returns:
            True if the user confirmed (y/yes/enter), False otherwise.
        """
        answer = Prompt.ask(f"[yellow]{prompt}[/yellow] [dim](y/N)[/dim]", default="n")
        return answer.strip().lower() in ("y", "yes")

    def prompt_pin(self) -> str:
        """Securely prompt the user for a PIN without echoing input.

        Returns:
            The entered PIN string.
        """
        return getpass.getpass("PIN: ")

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
        cmd = command.strip().lower().split()[0]
        if cmd == "/help":
            self._print_help()
        elif cmd == "/clear":
            os.system("cls" if os.name == "nt" else "clear")
        elif cmd == "/debug":
            self._debug = not self._debug
            state = "on" if self._debug else "off"
            self.print_system(f"Debug logging {state}.")
        elif cmd in ("/quit", "/exit", "/q"):
            self._console.print("[dim]Bye![/dim]")
            raise SystemExit(0)
        elif cmd == "/history":
            self._show_history()
        elif cmd == "/remember":
            # Everything after '/remember ' is the note text
            rest = command.strip()[len("/remember"):].strip()
            if rest:
                self._remember(rest)
            else:
                self.print_system("Usage: /remember <text to save>")
        elif cmd == "/recall":
            rest = command.strip()[len("/recall"):].strip()
            if rest:
                self._recall(rest)
            else:
                self.print_system("Usage: /recall <search query>")
        elif cmd == "/project":
            self._show_project()
        else:
            return False
        return True

    def _print_help(self) -> None:
        """Print the help table of slash commands."""
        table = Table(title="Dayzee Commands", show_header=True, header_style="bold cyan")
        table.add_column("Command", style="bold green", no_wrap=True)
        table.add_column("Description")
        for cmd, description in SLASH_COMMANDS.items():
            table.add_row(cmd, description)
        self._console.print(table)

    def _show_history(self) -> None:
        """Display recent conversation history from ConversationMemory."""
        mem = self.orchestrator._memory
        if mem is None:
            self.print_system("Memory is not available.")
            return

        recent = mem.get_recent(n=20)
        if not recent:
            self.print_system("No conversation history yet.")
            return

        table = Table(title="Recent History", show_header=True, header_style="bold cyan")
        table.add_column("#", style="dim", width=4)
        table.add_column("Role", style="bold", width=10)
        table.add_column("Content", overflow="fold")
        for idx, msg in enumerate(recent, 1):
            role_style = "green" if msg["role"] == "user" else "blue"
            content = msg["content"][:120] + ("…" if len(msg["content"]) > 120 else "")
            table.add_row(str(idx), f"[{role_style}]{msg['role']}[/{role_style}]", content)
        self._console.print(table)

    def _remember(self, text: str) -> None:
        """Save a user note to the vector store (user_notes collection)."""
        if self._vector_store is None:
            self.print_system("Vector store is not available.")
            return

        doc_id = self._vector_store.add("user_notes", text, metadata={"source": "user_command"})
        self._console.print(f"[green]✓ Remembered[/green] [dim](id: {doc_id})[/dim]")

    def _recall(self, query: str) -> None:
        """Search the vector store for relevant memories."""
        if self._vector_store is None:
            self.print_system("Vector store is not available.")
            return

        results = self._vector_store.search("user_notes", query, n=5)
        if not results:
            self.print_system("No matching memories found.")
            return

        table = Table(title="Recalled Memories", show_header=True, header_style="bold cyan")
        table.add_column("#", style="dim", width=4)
        table.add_column("Memory", overflow="fold")
        table.add_column("Distance", style="dim", width=10, justify="right")
        for idx, r in enumerate(results, 1):
            table.add_row(str(idx), r["text"], f"{r['distance']:.3f}")
        self._console.print(table)

    def set_vector_store(self, vector_store) -> None:
        """Attach a VectorStore for /remember and /recall commands.

        Args:
            vector_store: A VectorStore instance from memory/vector_store.py.
        """
        self._vector_store = vector_store

    def set_project_context(self, project_context) -> None:
        """Attach a ProjectContext for /project command.

        Args:
            project_context: A ProjectContext instance from memory/project_context.py.
        """
        self._project_context = project_context

    def _show_project(self) -> None:
        """Display the current project context (stack, sessions, issues)."""
        if self._project_context is None:
            self.print_system("No project context loaded.")
            return

        ctx = self._project_context
        profile = ctx.profile

        table = Table(title=f"Project: {profile.name}", show_header=True, header_style="bold cyan")
        table.add_column("Property", style="bold green", no_wrap=True)
        table.add_column("Value", overflow="fold")

        table.add_row("Root", profile.root)

        # Stack
        if profile.stack:
            stack_str = ", ".join(f"{s['language']}/{s['tool']}" for s in profile.stack)
            table.add_row("Stack", stack_str)
        else:
            table.add_row("Stack", "[dim]none detected[/dim]")

        if profile.git_branch:
            table.add_row("Git Branch", profile.git_branch)

        table.add_row("Sessions", str(profile.session_count))

        if profile.last_opened:
            table.add_row("Last Opened", profile.last_opened)

        self._console.print(table)

        # Show recent session history
        if ctx.sessions:
            sess_table = Table(title="Recent Sessions", show_header=True, header_style="bold cyan")
            sess_table.add_column("#", style="dim", width=4)
            sess_table.add_column("Timestamp", width=20)
            sess_table.add_column("Summary", overflow="fold")
            for idx, s in enumerate(ctx.sessions[-5:], 1):
                sess_table.add_row(str(idx), s.timestamp, s.summary)
            self._console.print(sess_table)
