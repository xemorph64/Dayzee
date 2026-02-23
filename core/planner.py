"""
core/planner.py — LLM-based task planner and step executor.

When the SemanticRouter determines a query needs tools, the Planner decides
HOW to fulfil it:

  - Simple (single tool): skip planning, call the tool directly.
  - Complex (multi-step): ask the LLM to produce an ExecutionPlan, then the
    StepExecutor runs each step, forwarding results between them.

Architecture:
    ┌──────────────┐     ┌───────────┐
    │ SemanticRouter│ ──► │  Planner  │
    │ (which tools) │     │ (how/order)│
    └──────────────┘     └─────┬─────┘
                               │
                         ┌─────▼──────┐
                         │ StepExecutor│
                         │ (run steps) │
                         └─────┬──────┘
                               │
                          Final answer

The Planner uses a single LLM call (qwen3:8b, think=False, temp=0.1) to
produce a JSON execution plan.  This is fundamentally different from the old
ReAct loop which improvised step-by-step.

Usage:
    from core.planner import Planner
    planner = Planner(brain, tool_registry)
    plan = planner.make_plan(user_input, relevant_tools)
    for token in planner.execute_plan(plan, history):
        print(token, end="", flush=True)
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Generator, Optional

from loguru import logger


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class ToolStep:
    """A single step in an execution plan.

    Attributes:
        tool:        Name of the tool to call.
        args:        Dict of argument name → value (or $PREV to reference
                     the previous step's output).
        description: Human-readable description of what this step does.
    """
    tool: str
    args: dict = field(default_factory=dict)
    description: str = ""


@dataclass
class ExecutionPlan:
    """A sequence of tool calls to fulfil a user request.

    Attributes:
        query:    The original user query.
        steps:    Ordered list of ToolSteps.
        summary:  One-line summary of what the plan does.
    """
    query: str
    steps: list[ToolStep] = field(default_factory=list)
    summary: str = ""


# ---------------------------------------------------------------------------
# Planner
# ---------------------------------------------------------------------------

# The planning prompt template.  The LLM sees the query, available tools,
# and must output a strict JSON execution plan.
_PLAN_PROMPT = """\
You are a task planner. Given a user request and available tools, produce an
execution plan as a JSON object.

RULES:
1. Output ONLY valid JSON — no markdown fences, no extra text.
2. Use the exact tool names from the list below.
3. Each step has: "tool" (string), "args" (object), "description" (string).
4. If a step needs the output of a previous step, use the string "$PREV"
   (or "$STEP_1", "$STEP_2", etc.) as the argument value.
5. Use the minimum number of steps needed — do NOT over-plan.
6. If the task needs only ONE tool, produce a plan with one step.
7. If no tools are needed (it's just a question), return: {{"steps": []}}

OUTPUT FORMAT:
{{
  "summary": "brief description of the plan",
  "steps": [
    {{"tool": "tool_name", "args": {{"key": "value"}}, "description": "what this does"}}
  ]
}}

AVAILABLE TOOLS:
{tool_schemas}

USER REQUEST:
{query}
"""


class Planner:
    """Creates and executes multi-step tool plans.

    Attributes:
        brain:          Brain instance for LLM calls.
        _tool_registry: ToolRegistry for executing tool calls.
    """

    def __init__(self, brain, tool_registry) -> None:
        """Initialise the Planner.

        Args:
            brain:          Brain instance (for LLM planning calls).
            tool_registry:  ToolRegistry instance (for tool execution).
        """
        self.brain = brain
        self._tool_registry = tool_registry

    # ------------------------------------------------------------------
    # Plan creation
    # ------------------------------------------------------------------

    def make_plan(
        self,
        user_input: str,
        relevant_tools: Optional[list[str]] = None,
    ) -> ExecutionPlan:
        """Ask the LLM to produce an execution plan for the query.

        Args:
            user_input:     The raw user message.
            relevant_tools: Optional list of tool names to limit the
                            planning scope. If None, all tools are offered.

        Returns:
            An ExecutionPlan (may have 0 steps if no tools are needed).
        """
        # Get tool schemas (optionally filtered to relevant tools)
        all_schemas = self._tool_registry.get_schemas()
        if relevant_tools:
            schemas = [s for s in all_schemas if s["name"] in relevant_tools]
            # Always include a few extra in case the router missed something
            if len(schemas) < 3:
                schemas = all_schemas
        else:
            schemas = all_schemas

        tool_schemas_text = json.dumps(schemas, indent=2)

        prompt = _PLAN_PROMPT.format(
            tool_schemas=tool_schemas_text,
            query=user_input,
        )

        # Single LLM call to produce the plan
        logger.debug("Planner: requesting plan for: {!r}", user_input[:80])
        raw = self._call_planner_llm(prompt)

        if not raw:
            logger.warning("Planner: LLM returned empty response")
            return ExecutionPlan(query=user_input)

        return self._parse_plan(raw, user_input)

    # ------------------------------------------------------------------
    # Plan execution
    # ------------------------------------------------------------------

    def execute_plan(
        self,
        plan: ExecutionPlan,
        history: list[dict],
        user_input: str,
    ) -> Generator[str, None, None]:
        """Execute an ExecutionPlan step by step, then stream the final answer.

        Results from each step are collected and forwarded. After all steps
        complete, the LLM is asked to produce a final human-friendly response
        using the collected data.

        Args:
            plan:       The ExecutionPlan to execute.
            history:    Current conversation history.
            user_input: Original user query (for the final answer prompt).

        Yields:
            String tokens of the final response.
        """
        if not plan.steps:
            # No tools needed — just chat
            logger.debug("Planner: empty plan, falling back to chat")
            yield from self.brain.chat(history, mode="chat")
            return

        step_results: list[str] = []

        for i, step in enumerate(plan.steps):
            logger.debug(
                "Planner: executing step {}/{}: {} — {}",
                i + 1, len(plan.steps), step.tool, step.description,
            )

            # Resolve $PREV / $STEP_N references in args
            resolved_args = self._resolve_args(step.args, step_results)

            # Execute the tool
            try:
                result = self._tool_registry.execute(step.tool, resolved_args)
            except Exception as exc:  # noqa: BLE001
                result = f"Error: tool '{step.tool}' failed: {exc}"
                logger.warning("Planner: step {} failed: {}", i + 1, exc)

            step_results.append(f"[Step {i + 1}: {step.tool}] {result}")
            logger.debug("Planner: step {} result: {} chars", i + 1, len(result))

        # Build final answer from all step results
        results_block = "\n\n".join(step_results)
        final_history = list(history)
        final_history.append({
            "role": "user",
            "content": (
                f"I executed the following steps to answer your request:\n\n"
                f"{results_block}\n\n"
                f"Original request: {user_input}\n\n"
                f"Now provide a clear, helpful response based on the data above."
            ),
        })

        yield from self.brain.chat(final_history, mode="chat")

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _call_planner_llm(self, prompt: str) -> str:
        """Make a non-streaming LLM call for planning.

        Uses the 'tools' preset (low temperature, think=False) for
        reliable JSON output.

        Args:
            prompt: The full planning prompt.

        Returns:
            Raw string response from the model.
        """
        preset = self.brain._get_preset("tools")
        messages = self.brain._build_messages(
            [{"role": "user", "content": prompt}],
            preset,
        )

        kwargs = dict(
            model=preset.name,
            messages=messages,
            stream=False,
            options={"temperature": 0.1},
        )
        if self.brain._supports_think(preset.name):
            kwargs["think"] = False

        try:
            response = self.brain._client.chat(**kwargs)
            return (response.message.content or "").strip()
        except Exception as exc:  # noqa: BLE001
            logger.error("Planner LLM call failed: {}", exc)
            return ""

    def _parse_plan(self, raw: str, query: str) -> ExecutionPlan:
        """Parse the LLM's JSON response into an ExecutionPlan.

        Handles JSON wrapped in markdown fences, embedded in prose, etc.

        Args:
            raw:   Raw LLM response string.
            query: The original user query (for the plan).

        Returns:
            A parsed ExecutionPlan, or an empty plan if parsing fails.
        """
        text = raw.strip()

        # Strip markdown fences
        if text.startswith("```"):
            lines = text.splitlines()
            text = "\n".join(ln for ln in lines if not ln.startswith("```")).strip()

        # Try direct JSON parse
        plan_data = self._try_parse_json(text)

        # Try extracting embedded JSON object
        if plan_data is None:
            import re
            match = re.search(r"\{[\s\S]*\}", text)
            if match:
                plan_data = self._try_parse_json(match.group(0).strip())

        if plan_data is None:
            logger.warning("Planner: could not parse plan JSON: {!r}", raw[:200])
            return ExecutionPlan(query=query)

        # Build the ExecutionPlan
        steps = []
        for step_data in plan_data.get("steps", []):
            if not isinstance(step_data, dict):
                continue
            tool_name = step_data.get("tool", "")
            if not tool_name:
                continue
            steps.append(ToolStep(
                tool=tool_name,
                args=step_data.get("args", {}),
                description=step_data.get("description", ""),
            ))

        plan = ExecutionPlan(
            query=query,
            steps=steps,
            summary=plan_data.get("summary", ""),
        )

        logger.debug(
            "Planner: parsed plan with {} steps: {}",
            len(steps), plan.summary,
        )
        return plan

    @staticmethod
    def _try_parse_json(text: str) -> Optional[dict]:
        """Attempt to parse text as JSON, returning None on failure."""
        try:
            data = json.loads(text)
            return data if isinstance(data, dict) else None
        except (json.JSONDecodeError, ValueError):
            return None

    @staticmethod
    def _resolve_args(
        args: dict,
        step_results: list[str],
    ) -> dict:
        """Resolve $PREV and $STEP_N references in tool arguments.

        Replaces:
          - "$PREV"   → output of the most recent step
          - "$STEP_1" → output of step 1 (1-indexed)
          - "$STEP_2" → output of step 2
          etc.

        Args:
            args:         Original argument dict from the plan.
            step_results: List of results from previously executed steps.

        Returns:
            A new dict with references resolved to actual values.
        """
        resolved = {}
        for key, value in args.items():
            if isinstance(value, str):
                if value == "$PREV" and step_results:
                    resolved[key] = step_results[-1]
                elif value.startswith("$STEP_"):
                    try:
                        idx = int(value.replace("$STEP_", "")) - 1
                        if 0 <= idx < len(step_results):
                            resolved[key] = step_results[idx]
                        else:
                            resolved[key] = value  # Keep original if out of range
                    except ValueError:
                        resolved[key] = value
                else:
                    resolved[key] = value
            else:
                resolved[key] = value
        return resolved
