"""
core/executor.py — Stage 3 of the V3 orchestration pipeline.

The Executor takes a validated ExecutionPlan from Stage 2 and runs each
step through an Act → Observe → Reflect cycle. It handles errors by
classifying them and applying recovery strategies instead of blindly
retrying.

Architecture:
    ┌─────────────┐
    │ ExecutionPlan│
    │ (from Stage 2)│
    └──────┬──────┘
           │
     ┌─────▼─────┐  for each ToolStep:
     │  EXECUTOR  │
     │            │  1. ACT     — call the tool with resolved args
     │  Act →     │  2. OBSERVE — check result (success/failure/size)
     │  Observe → │  3. REFLECT — if failed, classify error → retry or skip
     │  Reflect   │
     └──────┬─────┘
            │
     List[StepResult]  →  passed to Stage 4 (Respond)

Error classification (inspired by OpenClaw):
    wrong_tool     → mark tool as failed, skip step
    bad_params     → fix params based on error message, retry same tool
    timeout        → retry once with same params
    unrecoverable  → skip step, continue with remaining steps

Usage:
    from core.executor import Executor
    executor = Executor(tool_registry)
    results = executor.execute(plan)
    # results is a list of StepResult with success status + output
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from loguru import logger

from core.planner import ExecutionPlan, ToolStep, Planner


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

class StepStatus(str, Enum):
    """Execution status for a single step."""
    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED = "skipped"
    RETRIED = "retried"


class FailureClass(str, Enum):
    """Error classification for failed steps."""
    WRONG_TOOL = "wrong_tool"
    BAD_PARAMS = "bad_params"
    TIMEOUT = "timeout"
    UNRECOVERABLE = "unrecoverable"


@dataclass
class StepResult:
    """Result of executing a single plan step.

    Attributes:
        step_index:    0-based index in the plan.
        tool:          Tool name that was called.
        args:          Arguments passed to the tool (after resolution).
        status:        Execution status.
        output:        String output from the tool (or error message).
        duration_ms:   Wall-clock time for the step in milliseconds.
        retries:       Number of retry attempts made.
        failure_class: If failed, the classified failure type.
        description:   Human-readable description from the plan step.
    """
    step_index: int
    tool: str
    args: dict = field(default_factory=dict)
    status: StepStatus = StepStatus.SUCCESS
    output: str = ""
    duration_ms: float = 0.0
    retries: int = 0
    failure_class: Optional[FailureClass] = None
    description: str = ""

    @property
    def succeeded(self) -> bool:
        """Whether this step completed successfully."""
        return self.status in (StepStatus.SUCCESS, StepStatus.RETRIED)


@dataclass
class ExecutionResult:
    """Aggregate result from executing a full plan.

    Attributes:
        plan:           The ExecutionPlan that was executed.
        step_results:   Ordered list of StepResult objects.
        total_duration_ms: Total wall-clock time for all steps.
        all_succeeded:  True if every step succeeded (or was retried successfully).
    """
    plan: ExecutionPlan
    step_results: list[StepResult] = field(default_factory=list)
    total_duration_ms: float = 0.0

    @property
    def all_succeeded(self) -> bool:
        """Whether all steps completed successfully."""
        return all(r.succeeded for r in self.step_results)

    @property
    def outputs(self) -> list[str]:
        """List of output strings from all steps (for response composition)."""
        return [r.output for r in self.step_results]

    @property
    def summary_block(self) -> str:
        """Formatted summary of all step results for the response LLM.

        Returns:
            Multi-line string with step-by-step results.
        """
        lines = []
        for r in self.step_results:
            status_icon = "✓" if r.succeeded else "✗"
            retried = f" (retried {r.retries}x)" if r.retries > 0 else ""
            lines.append(
                f"[Step {r.step_index + 1}: {r.tool} — {status_icon}{retried}]\n"
                f"{r.output}"
            )
        return "\n\n".join(lines)


# ---------------------------------------------------------------------------
# Executor
# ---------------------------------------------------------------------------

class Executor:
    """Stage 3 — execute validated plans with Act/Observe/Reflect.

    Runs each ToolStep sequentially, resolving $PREV/$STEP_N references
    and handling failures with error classification and retry logic.

    Attributes:
        _tool_registry: ToolRegistry for executing tool calls.
        _max_retries:   Maximum retry attempts per step.
    """

    MAX_RETRIES = 1  # Keep low for local inference speed

    def __init__(self, tool_registry) -> None:
        """Initialise the Executor.

        Args:
            tool_registry: ToolRegistry instance for tool execution.
        """
        self._tool_registry = tool_registry

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def execute(self, plan: ExecutionPlan) -> ExecutionResult:
        """Execute all steps in a plan and return structured results.

        Each step goes through Act → Observe → Reflect:
          - Act:     Call the tool with resolved arguments.
          - Observe: Check the result for success/failure signals.
          - Reflect: If failed, classify the error and decide on recovery.

        Args:
            plan: A validated ExecutionPlan from Stage 2.

        Returns:
            An ExecutionResult with per-step results.
        """
        logger.debug(
            "Executor: executing plan with {} steps: {!r}",
            len(plan.steps), plan.summary[:60],
        )

        total_start = time.perf_counter()
        step_results: list[StepResult] = []
        raw_outputs: list[str] = []  # Raw outputs for $PREV/$STEP_N resolution

        for i, step in enumerate(plan.steps):
            result = self._execute_step(i, step, raw_outputs)
            step_results.append(result)

            if result.succeeded:
                raw_outputs.append(result.output)
            else:
                # Failed step — push empty string so $STEP_N indices stay aligned
                raw_outputs.append(f"[FAILED: {result.output}]")

        total_duration = (time.perf_counter() - total_start) * 1000

        exec_result = ExecutionResult(
            plan=plan,
            step_results=step_results,
            total_duration_ms=total_duration,
        )

        # Log summary
        succeeded = sum(1 for r in step_results if r.succeeded)
        failed = len(step_results) - succeeded
        logger.info(
            "Executor: done — {}/{} steps succeeded, {:.0f}ms total",
            succeeded, len(step_results), total_duration,
        )
        if failed > 0:
            for r in step_results:
                if not r.succeeded:
                    logger.warning(
                        "  Step {} ({}) failed: {} — {}",
                        r.step_index + 1, r.tool,
                        r.failure_class, r.output[:100],
                    )

        return exec_result

    # ------------------------------------------------------------------
    # Per-step execution (Act → Observe → Reflect)
    # ------------------------------------------------------------------

    def _execute_step(
        self,
        index: int,
        step: ToolStep,
        previous_outputs: list[str],
    ) -> StepResult:
        """Execute a single step with Act/Observe/Reflect cycle.

        Args:
            index:            0-based step index.
            step:             The ToolStep to execute.
            previous_outputs: Outputs from all previous steps (for resolution).

        Returns:
            A StepResult with status and output.
        """
        logger.debug(
            "Executor: step {}/{} — ACT: {}({})",
            index + 1, "?", step.tool, _truncate_args(step.args),
        )

        retries = 0
        last_error = ""

        for attempt in range(1 + self.MAX_RETRIES):
            start = time.perf_counter()

            # --- ACT ---
            resolved_args = Planner.resolve_args(step.args, previous_outputs)
            try:
                output = self._tool_registry.execute(step.tool, resolved_args)
            except Exception as exc:  # noqa: BLE001
                output = f"Error: {exc}"

            duration = (time.perf_counter() - start) * 1000

            # --- OBSERVE ---
            is_error = self._observe(output)

            if not is_error:
                # Success
                status = StepStatus.RETRIED if retries > 0 else StepStatus.SUCCESS
                logger.debug(
                    "Executor: step {} — OBSERVE: success ({:.0f}ms, {} chars)",
                    index + 1, duration, len(output),
                )
                return StepResult(
                    step_index=index,
                    tool=step.tool,
                    args=resolved_args,
                    status=status,
                    output=output,
                    duration_ms=duration,
                    retries=retries,
                    description=step.description,
                )

            # --- REFLECT ---
            failure = self._reflect(output, step)
            last_error = output
            logger.debug(
                "Executor: step {} — REFLECT: {} (attempt {}/{})",
                index + 1, failure.value, attempt + 1, 1 + self.MAX_RETRIES,
            )

            if failure == FailureClass.BAD_PARAMS and attempt < self.MAX_RETRIES:
                # Try to fix params and retry
                step = self._fix_params(step, output)
                retries += 1
                continue

            if failure == FailureClass.TIMEOUT and attempt < self.MAX_RETRIES:
                # Retry once for timeouts
                retries += 1
                continue

            # wrong_tool or unrecoverable or out of retries — fail
            break

        return StepResult(
            step_index=index,
            tool=step.tool,
            args=resolved_args if 'resolved_args' in dir() else step.args,
            status=StepStatus.FAILED,
            output=last_error,
            duration_ms=duration if 'duration' in dir() else 0.0,
            retries=retries,
            failure_class=failure if 'failure' in dir() else FailureClass.UNRECOVERABLE,
            description=step.description,
        )

    # ------------------------------------------------------------------
    # Observe — check tool output for error signals
    # ------------------------------------------------------------------

    @staticmethod
    def _observe(output: str) -> bool:
        """Check whether a tool output indicates an error.

        Looks for common error patterns in tool output strings.

        Args:
            output: Raw string output from the tool.

        Returns:
            True if the output looks like an error, False if success.
        """
        if not output:
            return True  # Empty output is suspicious

        error_signals = (
            "Error:",
            "Error running tool",
            "Permission denied:",
            "not found",
            "Traceback (most recent",
            "failed:",
            "timed out",
            "timeout",
        )

        # Only check the first 500 chars for error signals
        # (long outputs with "error" in body might be valid search results)
        head = output[:500].lower()
        output_lower = output[:200]

        for signal in error_signals:
            if output_lower.startswith(signal) or output.startswith(signal):
                return True

        # Check for the registry-format error strings
        if output.startswith("Error:") or output.startswith("Permission denied:"):
            return True

        return False

    # ------------------------------------------------------------------
    # Reflect — classify the error
    # ------------------------------------------------------------------

    @staticmethod
    def _reflect(output: str, step: ToolStep) -> FailureClass:
        """Classify a failed tool output into a FailureClass.

        Uses pattern matching on the error message to determine the
        appropriate recovery strategy.

        Args:
            output: The error output from the tool.
            step:   The ToolStep that failed.

        Returns:
            A FailureClass indicating the type of failure.
        """
        text = output.lower()

        # Timeout patterns
        if any(kw in text for kw in ("timed out", "timeout", "deadline exceeded")):
            return FailureClass.TIMEOUT

        # Wrong tool / not found
        if "not found" in text and "tool" in text:
            return FailureClass.WRONG_TOOL

        # Bad parameters
        if any(kw in text for kw in (
            "bad arguments",
            "missing required",
            "invalid argument",
            "type error",
            "typeerror",
            "unexpected keyword",
            "required parameter",
        )):
            return FailureClass.BAD_PARAMS

        # Permission / blocking
        if "permission denied" in text:
            return FailureClass.UNRECOVERABLE

        # Generic errors — try bad_params if args were involved
        if "error:" in text and step.args:
            return FailureClass.BAD_PARAMS

        return FailureClass.UNRECOVERABLE

    # ------------------------------------------------------------------
    # Fix params — attempt to repair arguments after BAD_PARAMS failure
    # ------------------------------------------------------------------

    @staticmethod
    def _fix_params(step: ToolStep, error_output: str) -> ToolStep:
        """Attempt to fix tool arguments based on the error message.

        Simple heuristic fixes:
          - If error mentions a missing key, try common alternatives.
          - If error mentions type mismatch, try casting.

        Args:
            step:         The failed ToolStep.
            error_output: The error message from the tool.

        Returns:
            A new ToolStep with potentially fixed arguments.
        """
        new_args = dict(step.args)

        # Common arg name mismatches
        _ARG_ALIASES = {
            "filepath": "path",
            "file_path": "path",
            "filename": "path",
            "file": "path",
            "search_query": "query",
            "search": "query",
            "text": "content",
            "data": "content",
            "url": "path",
            "application": "app_name",
            "app": "app_name",
            "name": "app_name",
        }

        # Try aliasing common arg name mismatches
        error_lower = error_output.lower()
        if "unexpected keyword argument" in error_lower:
            # Extract the bad arg name
            match = re.search(r"'(\w+)'", error_output)
            if match:
                bad_key = match.group(1)
                if bad_key in _ARG_ALIASES and bad_key in new_args:
                    correct_key = _ARG_ALIASES[bad_key]
                    new_args[correct_key] = new_args.pop(bad_key)
                    logger.debug(
                        "Executor: fixing param '{}' → '{}'",
                        bad_key, correct_key,
                    )

        return ToolStep(
            tool=step.tool,
            args=new_args,
            description=step.description,
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _truncate_args(args: dict, max_len: int = 80) -> str:
    """Truncate args dict to a readable string for logging.

    Args:
        args:    Arguments dict.
        max_len: Maximum output string length.

    Returns:
        Truncated string representation.
    """
    s = str(args)
    if len(s) > max_len:
        return s[:max_len] + "..."
    return s
