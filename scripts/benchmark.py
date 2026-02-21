"""
scripts/benchmark.py — Phase 0 model benchmarking tool.

Tests every Ollama model for the three things that matter for Dayzee Phase 1:
  1. Speed         — tokens per second (streaming, real wall-clock time)
  2. Reasoning     — can it do multi-step logic correctly?
  3. Tool calling  — does it emit valid JSON tool-call format?

Usage:
    python scripts/benchmark.py                    # test all candidate models
    python scripts/benchmark.py --model qwen3:8b   # test one model
    python scripts/benchmark.py --quick            # speed test only

Output: pretty Rich table to terminal + results saved to data/benchmark_results.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# Add project root to path so we can import core/
sys.path.insert(0, str(Path(__file__).parent.parent))

import ollama
from rich.console import Console
from rich.table import Table
from rich import box
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn

console = Console()

# ---------------------------------------------------------------------------
# Candidate models to benchmark
# ---------------------------------------------------------------------------

CANDIDATES = [
    "qwen3:8b",
    "qwen2.5-coder:7b",
    "qwen3:4b",
    "qwen3:14b",
    "qwen3:30b-a3b",
]

# ---------------------------------------------------------------------------
# Test prompts
# ---------------------------------------------------------------------------

SPEED_PROMPT = (
    "Count from 1 to 50, one number per line. Just the numbers, nothing else."
)

REASONING_PROMPT = (
    "I have 3 tasks: Task A takes 2 hours, Task B takes 3 hours, Task C takes 1 hour. "
    "I can only do one task at a time. I start at 9:00 AM. "
    "If I do A, then C, then B — what time do I finish? "
    "Show your working step by step, then give the final answer on its own line."
)

REASONING_EXPECTED_ANSWER = "3:00 PM"  # 9:00 + 2h + 1h + 3h = 3:00 PM

TOOL_CALL_PROMPT = (
    'You are a function-calling assistant. '
    'Respond ONLY with a JSON object in this exact format: '
    '{"tool": "<tool_name>", "args": {<key>: <value>}}. '
    'No other text.\n\n'
    'Available tools:\n'
    '- read_file(path: str): Read a file from disk\n'
    '- web_search(query: str): Search the web\n\n'
    'Task: Read the file at path "main.py"'
)

TOOL_CALL_EXPECTED = {"tool": "read_file", "args": {"path": "main.py"}}

# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------

@dataclass
class BenchmarkResult:
    """Results for a single model across all tests."""

    model: str
    available: bool

    # Speed test
    speed_tokens_per_sec: Optional[float] = None
    speed_total_tokens: Optional[int] = None
    speed_wall_time_sec: Optional[float] = None

    # Reasoning test
    reasoning_response: Optional[str] = None
    reasoning_answer_correct: Optional[bool] = None
    reasoning_time_sec: Optional[float] = None

    # Tool-call test
    tool_call_raw: Optional[str] = None
    tool_call_valid_json: Optional[bool] = None
    tool_call_correct_tool: Optional[bool] = None
    tool_call_correct_args: Optional[bool] = None
    tool_call_time_sec: Optional[float] = None

    error: Optional[str] = None


# ---------------------------------------------------------------------------
# Core benchmarking functions
# ---------------------------------------------------------------------------

def is_model_available(model: str) -> bool:
    """Return True if the model is pulled and available in Ollama."""
    try:
        models = ollama.list()
        names = [m.model for m in models.models]
        # Allow prefix match: "qwen3:8b" matches "qwen3:8b-q5_k_m" etc.
        return any(n.startswith(model.split(":")[0] + ":" + model.split(":")[1]) if ":" in model else n.startswith(model) for n in names) or model in names
    except Exception:
        return False


def supports_think(model: str) -> bool:
    """Return True if this model supports the think=True/False parameter.

    Currently only Qwen3 models in Ollama support the think parameter.
    Passing it to other models returns HTTP 400.
    """
    return "qwen3" in model.lower()


def run_speed_test(model: str) -> tuple[float, int, float]:
    """Stream a completion and measure tokens/sec.

    Runs with think=False so we measure raw generation speed, not
    thinking-mode latency. qwen3 models have thinking ON by default
    in Ollama; always control it explicitly.

    Returns:
        (tokens_per_sec, total_tokens, wall_time_sec)
    """
    token_count = 0
    start = time.perf_counter()

    kwargs = {"think": False} if supports_think(model) else {}
    for chunk in ollama.chat(
        model=model,
        messages=[{"role": "user", "content": SPEED_PROMPT}],
        stream=True,
        **kwargs,
    ):
        if chunk.message and chunk.message.content:
            token_count += 1  # each streamed chunk ≈ 1 token

    wall_time = time.perf_counter() - start
    tps = token_count / wall_time if wall_time > 0 else 0.0
    return tps, token_count, wall_time


def run_reasoning_test(model: str) -> tuple[str, bool, float]:
    """Run the reasoning prompt with think=True and check if the final answer is correct.

    Uses thinking mode (think=True) because this is exactly how Dayzee will
    use the model for deep reasoning tasks.

    Returns:
        (full_response, answer_correct, wall_time_sec)
    """
    response_text = ""
    start = time.perf_counter()

    kwargs = {"think": True} if supports_think(model) else {}
    for chunk in ollama.chat(
        model=model,
        messages=[{"role": "user", "content": REASONING_PROMPT}],
        stream=True,
        **kwargs,
    ):
        if chunk.message and chunk.message.content:
            response_text += chunk.message.content

    wall_time = time.perf_counter() - start
    # Check if answer appears anywhere in the response (case-insensitive)
    answer_correct = REASONING_EXPECTED_ANSWER.lower() in response_text.lower()
    return response_text, answer_correct, wall_time


def run_tool_call_test(model: str) -> tuple[str, bool, bool, bool, float]:
    """Run the tool-call prompt with think=False and validate the JSON output.

    Uses think=False because tool-call parsing requires deterministic structured
    output — thinking mode hurts JSON compliance here.

    Returns:
        (raw_response, valid_json, correct_tool, correct_args, wall_time_sec)
    """
    response_text = ""
    start = time.perf_counter()

    kwargs = {"think": False} if supports_think(model) else {}
    for chunk in ollama.chat(
        model=model,
        messages=[{"role": "user", "content": TOOL_CALL_PROMPT}],
        stream=True,
        **kwargs,
        options={"temperature": 0.0},
    ):
        if chunk.message and chunk.message.content:
            response_text += chunk.message.content

    wall_time = time.perf_counter() - start

    # Try to extract JSON from response (handle markdown code blocks)
    raw = response_text.strip()
    if "```" in raw:
        # Strip markdown fences
        lines = raw.split("\n")
        raw = "\n".join(l for l in lines if not l.strip().startswith("```"))

    try:
        parsed = json.loads(raw.strip())
        valid_json = True
        correct_tool = parsed.get("tool") == TOOL_CALL_EXPECTED["tool"]
        correct_args = parsed.get("args") == TOOL_CALL_EXPECTED["args"]
    except json.JSONDecodeError:
        valid_json = False
        correct_tool = False
        correct_args = False

    return response_text, valid_json, correct_tool, correct_args, wall_time


def benchmark_model(model: str, quick: bool = False) -> BenchmarkResult:
    """Run all benchmark tests for a single model.

    Args:
        model: Ollama model tag.
        quick: If True, only run the speed test.

    Returns:
        A populated BenchmarkResult.
    """
    result = BenchmarkResult(model=model, available=False)

    if not is_model_available(model):
        result.error = "Not pulled — run: ollama pull " + model
        return result

    result.available = True

    try:
        # 1. Speed test
        console.print(f"  [cyan]Speed test[/cyan]...", end=" ")
        tps, tokens, wall = run_speed_test(model)
        result.speed_tokens_per_sec = round(tps, 1)
        result.speed_total_tokens = tokens
        result.speed_wall_time_sec = round(wall, 2)
        console.print(f"[green]{tps:.1f} t/s[/green]")

        if quick:
            return result

        # 2. Reasoning test
        console.print(f"  [cyan]Reasoning test[/cyan]...", end=" ")
        resp, correct, wall = run_reasoning_test(model)
        result.reasoning_response = resp[:500]  # truncate for storage
        result.reasoning_answer_correct = correct
        result.reasoning_time_sec = round(wall, 2)
        status = "[green]✓ correct[/green]" if correct else "[red]✗ wrong[/red]"
        console.print(status)

        # 3. Tool-call test
        console.print(f"  [cyan]Tool-call test[/cyan]...", end=" ")
        raw, valid, c_tool, c_args, wall = run_tool_call_test(model)
        result.tool_call_raw = raw[:200]
        result.tool_call_valid_json = valid
        result.tool_call_correct_tool = c_tool
        result.tool_call_correct_args = c_args
        result.tool_call_time_sec = round(wall, 2)
        if valid and c_tool and c_args:
            tc_status = "[green]✓ perfect[/green]"
        elif valid and c_tool:
            tc_status = "[yellow]~ tool ok, args off[/yellow]"
        elif valid:
            tc_status = "[yellow]~ valid JSON, wrong tool[/yellow]"
        else:
            tc_status = "[red]✗ invalid JSON[/red]"
        console.print(tc_status)

    except Exception as e:
        result.error = str(e)
        console.print(f"[red]ERROR: {e}[/red]")

    return result


# ---------------------------------------------------------------------------
# Output formatting
# ---------------------------------------------------------------------------

def print_results_table(results: list[BenchmarkResult]) -> None:
    """Print a Rich summary table of all benchmark results."""
    table = Table(
        title="Dayzee Phase 0 — Model Benchmark Results",
        box=box.ROUNDED,
        show_lines=True,
    )

    table.add_column("Model", style="bold cyan", no_wrap=True)
    table.add_column("Available", justify="center")
    table.add_column("Speed (t/s)", justify="right")
    table.add_column("Reasoning", justify="center")
    table.add_column("Tool JSON", justify="center")
    table.add_column("Notes")

    for r in results:
        if not r.available:
            table.add_row(
                r.model, "[red]✗[/red]", "—", "—", "—",
                f"[dim]{r.error}[/dim]",
            )
            continue

        speed = f"{r.speed_tokens_per_sec} t/s" if r.speed_tokens_per_sec else "—"

        if r.reasoning_answer_correct is None:
            reasoning = "—"
        else:
            reasoning = "[green]✓[/green]" if r.reasoning_answer_correct else "[red]✗[/red]"

        if r.tool_call_valid_json is None:
            tool_json = "—"
        elif r.tool_call_valid_json and r.tool_call_correct_tool and r.tool_call_correct_args:
            tool_json = "[green]✓ perfect[/green]"
        elif r.tool_call_valid_json and r.tool_call_correct_tool:
            tool_json = "[yellow]~ ok[/yellow]"
        elif r.tool_call_valid_json:
            tool_json = "[yellow]~ JSON ok[/yellow]"
        else:
            tool_json = "[red]✗ bad JSON[/red]"

        notes = r.error or ""

        table.add_row(
            r.model,
            "[green]✓[/green]",
            speed,
            reasoning,
            tool_json,
            notes,
        )

    console.print(table)


def print_recommendation(results: list[BenchmarkResult]) -> None:
    """Print a recommendation based on benchmark results."""
    available = [r for r in results if r.available and not r.error]
    if not available:
        console.print(Panel("[red]No models available. Pull at least qwen3:8b first.[/red]"))
        return

    # Score: speed × 0.4 + reasoning × 0.3 + tool_call × 0.3
    def score(r: BenchmarkResult) -> float:
        speed_score = min((r.speed_tokens_per_sec or 0) / 30.0, 1.0) * 40
        reason_score = 30 if r.reasoning_answer_correct else 0
        tool_score = (
            30 if (r.tool_call_correct_tool and r.tool_call_correct_args)
            else 15 if r.tool_call_correct_tool
            else 0
        )
        return speed_score + reason_score + tool_score

    scored = sorted(available, key=score, reverse=True)
    best = scored[0]

    lines = [f"[bold green]Recommended primary model: {best.model}[/bold green]"]
    lines.append(f"  Speed:     {best.speed_tokens_per_sec} t/s")
    if best.reasoning_answer_correct is not None:
        lines.append(f"  Reasoning: {'✓ correct' if best.reasoning_answer_correct else '✗ failed'}")
    if best.tool_call_valid_json is not None:
        lines.append(f"  Tool call: {'✓ valid JSON' if best.tool_call_valid_json else '✗ bad JSON'}")
    lines.append("")
    lines.append("Set in dayzee.yaml:")
    lines.append(f'  model:\n    chat:\n      name: "{best.model}"\n    tools:\n      name: "{best.model}"\n    reason:\n      name: "{best.model}"')

    console.print(Panel("\n".join(lines), title="Benchmark Recommendation", border_style="green"))


def save_results(results: list[BenchmarkResult], output_path: Path) -> None:
    """Save benchmark results to a JSON file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "results": [asdict(r) for r in results],
    }
    with output_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    console.print(f"\n[dim]Results saved to {output_path}[/dim]")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="benchmark",
        description="Dayzee Phase 0 model benchmark",
    )
    parser.add_argument(
        "--model", "-m",
        default=None,
        help="Test a single model instead of all candidates.",
    )
    parser.add_argument(
        "--quick", "-q",
        action="store_true",
        help="Speed test only (skip reasoning and tool-call tests).",
    )
    parser.add_argument(
        "--output", "-o",
        default="data/benchmark_results.json",
        help="Output JSON path (default: data/benchmark_results.json).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    models = [args.model] if args.model else CANDIDATES

    console.print(Panel(
        "[bold]Dayzee Phase 0 — Model Benchmark[/bold]\n"
        "Testing: speed · reasoning · tool-call JSON format",
        border_style="cyan",
    ))

    results: list[BenchmarkResult] = []

    for model in models:
        console.print(f"\n[bold]{model}[/bold]")
        result = benchmark_model(model, quick=args.quick)
        results.append(result)

    console.print()
    print_results_table(results)
    console.print()
    print_recommendation(results)
    save_results(results, Path(args.output))


if __name__ == "__main__":
    main()
