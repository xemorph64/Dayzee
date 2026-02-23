"""
main.py — Dayzee entry point.

Bootstraps everything and starts the interactive CLI or voice session.

Usage:
    python main.py                   # Start interactive CLI session
    python main.py --voice           # Start voice mode (mic + speaker)
    python main.py "your question"   # Single-shot mode (exits after response)
    python main.py --debug           # Enable verbose debug logging
"""

from __future__ import annotations

import argparse
import sys

from loguru import logger

# Remove loguru's default stderr handler immediately — tool imports trigger DEBUG
# logs at module load time (before setup_logging runs). setup_logging() will
# re-add the handler at the appropriate level.
logger.remove()

from core.config import load_config
from core.brain import Brain
from core.orchestrator import Orchestrator
from core.self_model import SelfModel
from core.reflection import ReflectionEngine
from tools.registry import ToolRegistry
from tools import file_ops, web_search, code_runner, app_control, system_info  # noqa: F401 – registers tools
from tools import self_tools  # noqa: F401 – registers self-awareness tools
from tools import window_manager, clipboard, keyboard_mouse  # noqa: F401 – Phase 5 automation
from tools import system_monitor, screenshot, media_control, notifications  # noqa: F401 – Phase 5 ecosystem
from tools import browser  # noqa: F401 – Phase 5 browser control
from memory.conversation import ConversationMemory
from memory.vector_store import VectorStore
from memory.project_context import ProjectContext
from memory.feedback import FeedbackStore
from security.permissions import PermissionGate
from interfaces.cli import CLI


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments.

    Returns:
        Parsed argparse.Namespace with attributes:
            query (str | None): Optional one-shot query string.
            voice (bool):       Start in voice mode (mic + speaker).
            debug (bool):       Enable verbose debug logging.
            config (str | None): Path to a custom config YAML file.
    """
    parser = argparse.ArgumentParser(
        prog="dayzee",
        description="Dayzee — your local AI assistant.",
    )
    parser.add_argument(
        "query",
        nargs="?",
        default=None,
        help="Optional: run a single query and exit.",
    )
    parser.add_argument(
        "--voice",
        action="store_true",
        help="Start in voice mode (microphone + speaker).",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable verbose debug logging.",
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Path to a custom dayzee.yaml config file.",
    )
    return parser.parse_args()


def setup_logging(debug: bool) -> None:
    """Configure loguru logging for the session.

    Args:
        debug: If True, show DEBUG-level messages to stderr.
               If False, show WARNING and above only.
    """
    logger.remove()
    level = "DEBUG" if debug else "WARNING"
    logger.add(sys.stderr, level=level, colorize=True, format="{level}: {message}")
    logger.add(
        "data/logs/dayzee.log",
        level="DEBUG",
        rotation="10 MB",
        retention="7 days",
        compression="gz",
    )


def bootstrap(args: argparse.Namespace):
    """Initialise all Dayzee components and wire them together.

    Args:
        args: Parsed CLI arguments.

    Returns:
        Tuple of (CLI, Orchestrator, DayzeeConfig) ready to run.
    """
    from pathlib import Path

    # Config
    config_path = Path(args.config) if args.config else None
    cfg = load_config(config_path)
    if args.debug:
        cfg.debug = True

    # Ensure data directories exist
    cfg.paths.ensure_dirs()

    # LLM interface
    brain = Brain(cfg)

    # Tool registry (tools were auto-registered at import time above)
    tools = ToolRegistry(cfg)

    # Memory
    memory = ConversationMemory(cfg)

    # Semantic / vector memory (ChromaDB)
    vector_store = VectorStore(cfg)

    # Auto-index Dayzee's own source code (skips if already indexed)
    project_root = Path(__file__).resolve().parent
    vector_store.index_self(project_root)

    # Per-project context (.jarvis/ folder)
    project_context = ProjectContext(project_root)

    # Orchestrator
    orchestrator = Orchestrator(cfg, brain)
    orchestrator.set_tools(tools)
    orchestrator.set_memory(memory)
    orchestrator.set_vector_store(vector_store)
    orchestrator.set_project_context(project_context)

    # Initialise Semantic Router + Planner (V2 orchestration)
    # Must be called AFTER set_tools() so tool descriptions can be embedded.
    try:
        orchestrator.init_router()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Semantic router init failed (keyword fallback active): {}", exc)

    # CLI (created before PermissionGate because it provides confirm/pin callbacks)
    cli = CLI(cfg, orchestrator)
    cli.set_vector_store(vector_store)
    cli.set_project_context(project_context)

    # Feedback collection (Phase 4)
    feedback_store = FeedbackStore(cfg)
    cli.set_feedback_store(feedback_store)

    # Self-model (Phase 4)
    self_model = SelfModel(cfg)

    # Wire self-tools with their dependencies
    self_tools.set_vector_store(vector_store)
    self_tools.set_self_model(self_model)
    self_tools.set_project_root(project_root)

    # Reflection engine (Phase 4) — periodic self-improvement analysis
    reflection = ReflectionEngine(cfg, brain, feedback_store, self_model)
    cli.set_reflection_engine(reflection)

    # Security — wire PermissionGate into tool registry and orchestrator
    gate = PermissionGate(cfg, confirm_fn=cli.confirm, pin_fn=cli.prompt_pin)
    tools.set_permission_gate(gate)
    orchestrator.set_permission_gate(gate)

    return cli, orchestrator, cfg


def main() -> None:
    """Entry point — parse args, bootstrap, and run."""
    args = parse_args()
    setup_logging(args.debug)

    cli, orchestrator, cfg = bootstrap(args)

    if args.query:
        # Single-shot mode: print response and exit
        for token in orchestrator.run(args.query):
            print(token, end="", flush=True)
        print()  # newline after streaming output
    elif args.voice:
        # Voice mode: mic → STT → LLM → TTS → speaker
        from voice.pipeline import VoicePipeline
        voice = VoicePipeline(cfg, orchestrator)
        voice.run()
    else:
        # Interactive CLI mode
        cli.run()


if __name__ == "__main__":
    main()
