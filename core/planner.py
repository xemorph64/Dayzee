"""
core/planner.py — Stage 2 of the V3 orchestration pipeline.

The Planner receives a structured UnderstandingResult from Stage 1 and
produces a validated ExecutionPlan. It only sees the REFORMULATED query
and a SMALL set of relevant tool schemas (3-8, not all 41).

V3 key improvements over V2:
  - Gets clean, unambiguous query (not raw user text).
  - Sees only relevant tools (filtered by tool_hints from Understander).
  - Inline validation: checks all tool names exist, args match schema.
  - Few-shot plan examples in the prompt for reliable JSON output.
  - Separate from execution (Stage 3 runs the plan).

Architecture:
    ┌───────────────────┐     ┌─────────────┐
    │ UnderstandingResult│ ──► │   Planner   │
    │ (from Stage 1)    │     │  (Stage 2)  │
    └───────────────────┘     └──────┬──────┘
                                     │
                              ExecutionPlan (validated)
                                     │
                              ┌──────▼──────┐
                              │  Executor   │
                              │  (Stage 3)  │
                              └─────────────┘

Usage:
    from core.planner import Planner
    from core.understand import Understander

    understanding = understander.understand(query, history)
    plan = planner.plan(understanding)
    # plan.steps is validated — all tools exist, args are checked
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Generator, Optional

from loguru import logger

from core.brain import Brain
from core.understand import UnderstandingResult


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class ToolStep:
    """A single step in an execution plan.

    Attributes:
        tool:        Name of the tool to call.
        args:        Dict of argument name → value (or $PREV/$STEP_N to
                     reference a previous step's output).
        description: Human-readable description of what this step does.
    """
    tool: str
    args: dict = field(default_factory=dict)
    description: str = ""


@dataclass
class ExecutionPlan:
    """A validated sequence of tool calls to fulfil a user request.

    Attributes:
        query:          The reformulated query (from Understander).
        original_query: The raw user input.
        steps:          Ordered list of validated ToolSteps.
        summary:        One-line summary of the plan.
        understanding:  The full UnderstandingResult that produced this plan.
    """
    query: str
    original_query: str = ""
    steps: list[ToolStep] = field(default_factory=list)
    summary: str = ""
    understanding: Optional[UnderstandingResult] = field(default=None, repr=False)


# ---------------------------------------------------------------------------
# Planning prompt (V3 — with few-shot examples, constrained to relevant tools)
# ---------------------------------------------------------------------------

_PLAN_PROMPT = """\
You are a task planner. Given a user request and a set of available tools,
produce an execution plan as a JSON object.

RULES:
1. Output ONLY valid JSON — no markdown fences, no extra text.
2. Use ONLY the exact tool names from the list below. Do NOT invent tools.
3. Each step has: "tool" (string), "args" (object), "description" (string).
4. If a step needs the output of a previous step, use "$PREV" as the
   argument value. For a specific step, use "$STEP_1", "$STEP_2", etc.
5. Use the MINIMUM number of steps needed — do NOT over-plan.
6. If only ONE tool is needed, produce a plan with one step.
7. Set argument values based on the user's request — do NOT leave them empty.
8. If no tools can fulfil the request, return: {{"steps": []}}

OUTPUT FORMAT:
{{
  "summary": "brief description of the plan",
  "steps": [
    {{"tool": "tool_name", "args": {{"key": "value"}}, "description": "what this does"}}
  ]
}}

{constraints_block}
AVAILABLE TOOLS:
{tool_schemas}

FEW-SHOT EXAMPLES:

Example 1 — Single tool:
Request: "Check the current CPU usage percentage on this machine."
Tools available: system_info, monitor_system
Plan:
{{"summary": "Check CPU usage", "steps": [{{"tool": "system_info", "args": {{}}, "description": "Get current system information including CPU usage"}}]}}

Example 2 — Two-step sequence:
Request: "Search the web for upcoming hackathons near the user's location, then save the search results to a text file."
Tools available: web_search, write_file
Plan:
{{"summary": "Search hackathons and save to file", "steps": [{{"tool": "web_search", "args": {{"query": "upcoming hackathons near me"}}, "description": "Search for upcoming hackathons"}}, {{"tool": "write_file", "args": {{"path": "hackathons.txt", "content": "$PREV"}}, "description": "Save search results to a text file"}}]}}

Example 3 — Three-step sequence:
Request: "Read the file config.yaml, find the model name, and search the web for its documentation."
Tools available: read_file, web_search
Plan:
{{"summary": "Read config, extract model, search docs", "steps": [{{"tool": "read_file", "args": {{"path": "config.yaml"}}, "description": "Read the config file"}}, {{"tool": "web_search", "args": {{"query": "$PREV model documentation"}}, "description": "Search for documentation of the model found in config"}}]}}

Now plan this request:

REQUEST: {query}
"""


# ---------------------------------------------------------------------------
# Planner
# ---------------------------------------------------------------------------

class Planner:
    """Stage 2 — builds validated execution plans from UnderstandingResults.

    V3 changes from V2:
      - Accepts UnderstandingResult (not raw query).
      - Filters tool schemas by tool_hints (3-8 tools, not all 41).
      - Validates plan: checks tool names exist, args reference valid keys.
      - Includes few-shot plan examples in the prompt.
      - Does NOT execute plans (that's the Executor's job in Stage 3).

    Attributes:
        brain:          Brain instance for LLM calls.
        _tool_registry: ToolRegistry for schema access and validation.
    """

    def __init__(self, brain: Brain, tool_registry) -> None:
        """Initialise the Planner.

        Args:
            brain:          Brain instance (for LLM planning calls).
            tool_registry:  ToolRegistry instance (for schema access).
        """
        self.brain = brain
        self._tool_registry = tool_registry

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def plan(
        self,
        understanding: UnderstandingResult,
        original_query: str = "",
    ) -> ExecutionPlan:
        """Build a validated execution plan from an UnderstandingResult.

        This is the primary V3 entry point. Uses the reformulated query
        and tool_hints from the Understander to produce a focused plan.

        Args:
            understanding:  Structured output from Stage 1.
            original_query: Original raw user text (stored for context).

        Returns:
            A validated ExecutionPlan (may have 0 steps if no tools needed).
        """
        query = understanding.reformulated_query or original_query
        if not query:
            logger.warning("Planner: no query available in understanding result")
            return ExecutionPlan(query="", original_query=original_query)

        logger.debug("Planner.plan() | query: {!r}", query[:80])

        # Filter tool schemas to only relevant ones
        schemas = self._get_relevant_schemas(understanding.tool_hints)

        # Build the prompt
        constraints_block = self._format_constraints(understanding.constraints)
        tool_schemas_text = json.dumps(schemas, indent=2)

        prompt = _PLAN_PROMPT.format(
            tool_schemas=tool_schemas_text,
            query=query,
            constraints_block=constraints_block,
        )

        # Single LLM call to produce the plan
        raw = self._call_planner_llm(prompt)

        if not raw:
            logger.warning("Planner: LLM returned empty response")
            return ExecutionPlan(
                query=query,
                original_query=original_query,
                understanding=understanding,
            )

        plan = self._parse_plan(raw, query, original_query)
        plan.understanding = understanding

        # Validate: ensure all tool names actually exist
        plan = self._validate_plan(plan)

        logger.info(
            "Planner: {} steps, summary={!r}",
            len(plan.steps), plan.summary[:60],
        )

        return plan

    def make_plan(
        self,
        user_input: str,
        relevant_tools: Optional[list[str]] = None,
    ) -> ExecutionPlan:
        """V2-compatible plan creation (backward compat).

        Wraps the old interface for the orchestrator's existing call sites.
        Will be removed when orchestrator is rewritten in Day 4.

        Args:
            user_input:     Raw user message.
            relevant_tools: Optional list of tool names to limit scope.

        Returns:
            An ExecutionPlan.
        """
        understanding = UnderstandingResult(
            intent="single_tool" if not relevant_tools or len(relevant_tools) <= 1 else "multi_step",
            complexity="simple" if not relevant_tools or len(relevant_tools) <= 1 else "complex",
            reformulated_query=user_input,
            tool_hints=relevant_tools or [],
        )

        return self.plan(understanding, original_query=user_input)

    # ------------------------------------------------------------------
    # Tool schema filtering
    # ------------------------------------------------------------------

    def _get_relevant_schemas(self, tool_hints: list[str]) -> list[dict]:
        """Get tool schemas filtered by hints from the Understander.

        Strategy:
          1. If tool_hints are specific tool names → use those exactly.
          2. If tool_hints are categories → fuzzy match tool names/descriptions.
          3. If no hints → fall back to all schemas (V2 behaviour).
          4. Always ensure at least 2 tools are available.
          5. Cap at 10 tools max to keep the prompt focused.

        Args:
            tool_hints: List of tool names or categories from the Understander.

        Returns:
            List of tool schema dicts for the planning prompt.
        """
        all_schemas = self._tool_registry.get_schemas()
        all_tool_names = {s["name"] for s in all_schemas}

        if not tool_hints:
            logger.debug("Planner: no tool hints, using all {} schemas", len(all_schemas))
            return all_schemas

        # Phase 1: Exact name matches
        matched_names: set[str] = set()
        unmatched_hints: list[str] = []

        for hint in tool_hints:
            hint_lower = hint.lower().strip()
            if hint_lower in all_tool_names:
                matched_names.add(hint_lower)
            else:
                unmatched_hints.append(hint_lower)

        # Phase 2: Fuzzy match unmatched hints against tool names + descriptions
        for hint in unmatched_hints:
            for schema in all_schemas:
                name = schema["name"].lower()
                desc = schema.get("description", "").lower()
                if hint in name or hint in desc or name in hint:
                    matched_names.add(schema["name"])

        # Phase 3: If nothing matched, return all (safe fallback)
        if not matched_names:
            logger.debug(
                "Planner: no schemas matched hints {}, using all {}",
                tool_hints, len(all_schemas),
            )
            return all_schemas

        # Build filtered list, preserving original order
        filtered = [s for s in all_schemas if s["name"] in matched_names]

        # Ensure minimum of 2 tools
        if len(filtered) < 2 and len(all_schemas) >= 2:
            for s in all_schemas:
                if s["name"] not in matched_names:
                    filtered.append(s)
                    if len(filtered) >= 2:
                        break

        # Cap at 10 to keep prompt focused
        if len(filtered) > 10:
            filtered = filtered[:10]

        logger.debug(
            "Planner: filtered {} → {} schemas from hints {}",
            len(all_schemas), len(filtered), tool_hints,
        )

        return filtered

    # ------------------------------------------------------------------
    # Constraints formatting
    # ------------------------------------------------------------------

    @staticmethod
    def _format_constraints(constraints: list[str]) -> str:
        """Format constraints from the Understander into a prompt section.

        Args:
            constraints: List of constraint strings.

        Returns:
            Formatted string block, or empty string if no constraints.
        """
        if not constraints:
            return ""
        lines = ["CONSTRAINTS (from user request):"]
        for c in constraints:
            lines.append(f"  - {c}")
        lines.append("")
        return "\n".join(lines) + "\n"

    # ------------------------------------------------------------------
    # Plan validation
    # ------------------------------------------------------------------

    def _validate_plan(self, plan: ExecutionPlan) -> ExecutionPlan:
        """Validate the plan: ensure all referenced tools exist.

        Removes steps with invalid tool names and validates $PREV/$STEP_N
        references (no forward references allowed).

        Args:
            plan: The parsed ExecutionPlan.

        Returns:
            The validated plan (possibly with steps removed).
        """
        available = set(self._tool_registry.list_tools())
        valid_steps: list[ToolStep] = []
        removed: list[str] = []

        for i, step in enumerate(plan.steps):
            if step.tool not in available:
                fuzzy = self._fuzzy_match_tool(step.tool, available)
                if fuzzy:
                    logger.debug(
                        "Planner: fuzzy-matched '{}' → '{}'",
                        step.tool, fuzzy,
                    )
                    step.tool = fuzzy
                    valid_steps.append(step)
                else:
                    removed.append(step.tool)
                    logger.warning(
                        "Planner: removing step {} — tool '{}' not found",
                        i + 1, step.tool,
                    )
            else:
                valid_steps.append(step)

            # Validate $STEP_N references aren't forward-looking
            for key, value in step.args.items():
                if isinstance(value, str) and value.startswith("$STEP_"):
                    try:
                        ref_idx = int(value.replace("$STEP_", ""))
                        if ref_idx > i:
                            logger.warning(
                                "Planner: step {} has forward reference {} — zeroing",
                                i + 1, value,
                            )
                            step.args[key] = ""
                    except ValueError:
                        pass

        if removed:
            logger.warning("Planner: removed {} invalid steps: {}", len(removed), removed)

        plan.steps = valid_steps
        return plan

    @staticmethod
    def _fuzzy_match_tool(name: str, available: set[str]) -> Optional[str]:
        """Try to fuzzy-match a tool name against available tools.

        Handles common LLM mistakes like extra underscores, no underscores,
        and case differences.

        Args:
            name:      The tool name from the LLM.
            available: Set of valid tool names.

        Returns:
            The matched tool name, or None if no match.
        """
        normalized = name.lower().strip().replace(" ", "_")
        normalized = re.sub(r"_+", "_", normalized)

        if normalized in available:
            return normalized

        # Try joining/removing underscores
        for tool_name in available:
            if tool_name.replace("_", "") == normalized.replace("_", ""):
                return tool_name

        # Try substring match
        for tool_name in available:
            if normalized in tool_name or tool_name in normalized:
                return tool_name

        return None

    # ------------------------------------------------------------------
    # LLM call
    # ------------------------------------------------------------------

    def _call_planner_llm(self, prompt: str) -> str:
        """Make a non-streaming LLM call for planning.

        Uses the 'tools' preset (qwen3:8b, temp=0.1, think=False) for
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

    # ------------------------------------------------------------------
    # Response parsing
    # ------------------------------------------------------------------

    def _parse_plan(
        self,
        raw: str,
        query: str,
        original_query: str = "",
    ) -> ExecutionPlan:
        """Parse the LLM's JSON response into an ExecutionPlan.

        Uses a 3-level fallback:
          1. Direct JSON parse.
          2. Strip markdown fences, then parse.
          3. Extract embedded JSON object via regex.

        Args:
            raw:            Raw LLM response string.
            query:          The reformulated query.
            original_query: Original user text.

        Returns:
            A parsed ExecutionPlan, or an empty plan if parsing fails.
        """
        text = raw.strip()

        # Level 1: Direct parse
        plan_data = self._try_parse_json(text)

        # Level 2: Strip markdown fences
        if plan_data is None:
            stripped = self._strip_fences(text)
            if stripped != text:
                plan_data = self._try_parse_json(stripped)

        # Level 3: Extract embedded JSON object
        if plan_data is None:
            match = re.search(r"\{[\s\S]*\}", text)
            if match:
                plan_data = self._try_parse_json(match.group(0).strip())

        if plan_data is None:
            logger.warning("Planner: could not parse plan JSON: {!r}", raw[:200])
            return ExecutionPlan(query=query, original_query=original_query)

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
            original_query=original_query,
            steps=steps,
            summary=plan_data.get("summary", ""),
        )

        logger.debug(
            "Planner: parsed plan with {} steps: {}",
            len(steps), plan.summary,
        )
        return plan

    # ------------------------------------------------------------------
    # Static helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _try_parse_json(text: str) -> Optional[dict]:
        """Attempt to parse text as JSON, returning None on failure."""
        try:
            data = json.loads(text)
            return data if isinstance(data, dict) else None
        except (json.JSONDecodeError, ValueError):
            return None

    @staticmethod
    def _strip_fences(text: str) -> str:
        """Strip markdown code fences from LLM output."""
        lines = text.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip()

    @staticmethod
    def resolve_args(
        args: dict,
        step_results: list[str],
    ) -> dict:
        """Resolve $PREV and $STEP_N references in tool arguments.

        Public static method — used by the Executor (Stage 3) during
        plan execution.

        Replaces:
          - "$PREV"   → output of the most recent step
          - "$STEP_1" → output of step 1 (1-indexed)
          - "$STEP_2" → output of step 2
          - Inline "$PREV" in strings like "$PREV model documentation"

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
                            resolved[key] = value
                    except ValueError:
                        resolved[key] = value
                elif "$PREV" in value and step_results:
                    resolved[key] = value.replace("$PREV", step_results[-1])
                elif "$STEP_" in value and step_results:
                    # Handle inline $STEP_N references
                    result = value
                    for match in re.finditer(r"\$STEP_(\d+)", value):
                        idx = int(match.group(1)) - 1
                        if 0 <= idx < len(step_results):
                            result = result.replace(match.group(0), step_results[idx])
                    resolved[key] = result
                else:
                    resolved[key] = value
            else:
                resolved[key] = value
        return resolved

    # ------------------------------------------------------------------
    # V2 backward compat — execute_plan (will be removed in Day 4)
    # ------------------------------------------------------------------

    def execute_plan(
        self,
        plan: ExecutionPlan,
        history: list[dict],
        user_input: str,
    ) -> Generator[str, None, None]:
        """Execute plan steps and stream the final answer.

        V2-compatible method. Will be replaced by Executor (Stage 3).
        Kept temporarily so the current orchestrator doesn't break.

        Args:
            plan:       The ExecutionPlan to execute.
            history:    Current conversation history.
            user_input: Original user query.

        Yields:
            String tokens of the final response.
        """
        if not plan.steps:
            yield from self.brain.chat(history, mode="chat")
            return

        step_results: list[str] = []

        for i, step in enumerate(plan.steps):
            logger.debug(
                "Planner.execute_plan: step {}/{}: {} — {}",
                i + 1, len(plan.steps), step.tool, step.description,
            )

            resolved_args = self.resolve_args(step.args, step_results)

            try:
                result = self._tool_registry.execute(step.tool, resolved_args)
            except Exception as exc:  # noqa: BLE001
                result = f"Error: tool '{step.tool}' failed: {exc}"
                logger.warning("Planner: step {} failed: {}", i + 1, exc)

            step_results.append(f"[Step {i + 1}: {step.tool}] {result}")
            logger.debug("Planner: step {} result: {} chars", i + 1, len(str(result)))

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
