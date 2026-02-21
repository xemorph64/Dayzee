"""
scripts/smoke_test.py — Quick sanity check before starting a dev session.

Verifies:
  1. Ollama server is reachable.
  2. The configured primary model (qwen3:8b) is available.
  3. The model can respond to a simple prompt (end-to-end check).
  4. core/config.py loads without errors.

Usage:
    python scripts/smoke_test.py

Exit code 0 = all good.  Exit code 1 = something is broken.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from rich.console import Console
from rich.table import Table
from rich import box

console = Console()

# Suppress loguru's default stderr handler so tool registration debug
# messages don't pollute the smoke test output. Checks use try/except instead.
from loguru import logger as _logger
_logger.remove()  # remove default stderr handler

CHECKS: list[tuple[str, str]] = []  # (label, status) filled in as we run


def check(label: str):
    """Decorator-style helper to run a named check and record pass/fail."""
    def decorator(fn):
        def wrapper():
            try:
                result = fn()
                CHECKS.append((label, "[green]✓ pass[/green]" if result else "[red]✗ fail[/red]"))
                return result
            except Exception as e:
                CHECKS.append((label, f"[red]✗ error: {e}[/red]"))
                return False
        return wrapper
    return decorator


@check("Config loads")
def test_config() -> bool:
    from core.config import load_config
    cfg = load_config()
    return cfg.model.chat.name != "" and cfg.ollama_host != ""


@check("Ollama reachable")
def test_ollama_reachable() -> bool:
    import ollama
    models = ollama.list()
    return isinstance(models.models, list)


@check("qwen3:8b available")
def test_primary_model() -> bool:
    import ollama
    models = ollama.list()
    names = [m.model for m in models.models]
    return any("qwen3:8b" in n for n in names)


@check("qwen2.5-coder:7b available")
def test_code_model() -> bool:
    import ollama
    models = ollama.list()
    names = [m.model for m in models.models]
    return any("qwen2.5-coder:7b" in n for n in names)


@check("Primary model responds")
def test_model_responds() -> bool:
    import ollama
    response = ""
    for chunk in ollama.chat(
        model="qwen3:8b",
        messages=[{"role": "user", "content": "Reply with the single word: hello"}],
        stream=True,
        think=False,  # qwen3 has thinking ON by default; disable for latency-sensitive checks
        options={"num_predict": 20},
    ):
        if chunk.message and chunk.message.content:
            response += chunk.message.content
    return len(response.strip()) > 0


@check("Tool registry loads")
def test_tool_registry() -> bool:
    from core.config import load_config
    from tools.registry import ToolRegistry
    import tools.file_ops  # noqa: F401
    import tools.web_search  # noqa: F401
    import tools.system_info  # noqa: F401
    cfg = load_config()
    reg = ToolRegistry(cfg)
    return len(reg.list_tools()) >= 3


def main() -> int:
    console.print("\n[bold cyan]Dayzee — Pre-session Smoke Test[/bold cyan]\n")

    # Run all checks
    test_config()
    test_ollama_reachable()
    test_primary_model()
    test_code_model()
    test_model_responds()
    test_tool_registry()

    # Results table
    table = Table(box=box.SIMPLE, show_header=False, padding=(0, 2))
    table.add_column("Check", style="bold")
    table.add_column("Status")
    for label, status in CHECKS:
        table.add_row(label, status)
    console.print(table)

    failures = [s for _, s in CHECKS if "fail" in s or "error" in s]
    if failures:
        console.print(f"\n[red]{len(failures)} check(s) failed. Fix before starting.[/red]\n")
        return 1
    else:
        console.print("\n[green]All checks passed — ready to build![/green]\n")
        return 0


if __name__ == "__main__":
    sys.exit(main())
