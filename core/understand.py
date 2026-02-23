"""
core/understand.py — Stage 1 of the V3 orchestration pipeline.

The Understander analyzes the user's raw input and produces a structured
UnderstandingResult *without seeing any tool schemas*. This separation is
the key insight of V3: the LLM's only job here is to understand WHAT the
user wants, not HOW to accomplish it (that's the planner's job).

Output:
    UnderstandingResult — a dataclass containing:
      - intent:             conversation | single_tool | multi_step | clarification_needed
      - complexity:         simple | complex
      - entities:           extracted files, URLs, apps, queries, etc.
      - constraints:        implicit + explicit constraints
      - ambiguity_score:    0.0 (crystal clear) → 1.0 (completely ambiguous)
      - confidence:         LLM's self-reported confidence
      - reformulated_query: clean, unambiguous rephrasing
      - tool_hints:         suggested tool categories

Architecture:
    ┌──────────┐
    │ Raw text │ ──► 1 LLM call (qwen3:8b, temp=0.1, think=False)
    └──────────┘          │
                          ▼
               UnderstandingResult (structured JSON)

Dependencies:
    - core.brain.Brain (LLM interface)
    - core.semantic_router.SemanticRouter (optional fast-path signal)

Usage:
    from core.understand import Understander
    understander = Understander(brain)
    result = understander.understand("search hackathons and save to file", history=[])
    print(result.intent)      # "multi_step"
    print(result.tool_hints)  # ["web_search", "write_file"]
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Optional

from loguru import logger

from core.brain import Brain


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class UnderstandingResult:
    """Structured output from the Understand stage.

    Attributes:
        intent:             High-level intent classification.
        complexity:         Whether the request is simple or complex.
        entities:           Extracted entities keyed by type.
        constraints:        List of constraints (implicit + explicit).
        ambiguity_score:    0.0 (clear) to 1.0 (completely ambiguous).
        confidence:         LLM confidence in this classification (0.0-1.0).
        reformulated_query: Clean rephrasing for downstream stages.
        tool_hints:         Suggested tool categories for the planner.
        raw_response:       Full LLM response text, for debugging.
    """

    intent: str = "conversation"
    complexity: str = "simple"
    entities: dict = field(default_factory=lambda: {
        "urls": [],
        "files": [],
        "apps": [],
        "queries": [],
        "dates": [],
        "locations": [],
    })
    constraints: list[str] = field(default_factory=list)
    ambiguity_score: float = 0.0
    confidence: float = 0.5
    reformulated_query: str = ""
    tool_hints: list[str] = field(default_factory=list)
    raw_response: str = ""


# Valid intent values — anything outside this set gets remapped
_VALID_INTENTS = {"conversation", "single_tool", "multi_step", "clarification_needed"}
_VALID_COMPLEXITY = {"simple", "complex"}


# ---------------------------------------------------------------------------
# Understand prompt
# ---------------------------------------------------------------------------

_UNDERSTAND_PROMPT = """\
You are an intent analyzer. Analyze the user's message and output a JSON object.
Do NOT answer the user's question. Do NOT suggest solutions. ONLY classify and extract.

OUTPUT FORMAT (strict JSON, no markdown fences, no extra text):
{{
  "intent": "<conversation|single_tool|multi_step|clarification_needed>",
  "complexity": "<simple|complex>",
  "entities": {{
    "urls": ["list of URLs mentioned or implied"],
    "files": ["filenames or paths mentioned"],
    "apps": ["application names mentioned"],
    "queries": ["search queries or topics to look up"],
    "dates": ["dates or time references"],
    "locations": ["places or location references"]
  }},
  "constraints": ["list of requirements, both explicit and implicit"],
  "ambiguity_score": <0.0 to 1.0>,
  "confidence": <0.0 to 1.0>,
  "reformulated_query": "A clear, unambiguous rephrasing of what the user wants",
  "tool_hints": ["suggested tool categories like: web_search, write_file, read_file, open_app, run_code, system_info, browse_url, take_screenshot, clipboard, keyboard, media, notification, window_manager"]
}}

INTENT DEFINITIONS:
- "conversation": Casual chat, greetings, opinions, questions that need NO tools
- "single_tool": Requires exactly ONE tool call (e.g. "what's my CPU usage?")
- "multi_step": Requires TWO OR MORE tool calls in sequence (e.g. "search X and save to file")
- "clarification_needed": The request is too vague or ambiguous to act on

RULES:
1. Output ONLY the JSON object — no other text before or after
2. "ambiguity_score" > 0.6 → set intent to "clarification_needed"
3. If the message is a greeting, opinion, or general question → intent is "conversation"
4. If the message mentions a URL or website → include it in entities.urls
5. Extract ALL implicit constraints (e.g. "near me" → location constraint)
6. "tool_hints" should be general categories, NOT specific tool function names
7. "reformulated_query" should resolve pronouns and ambiguity

FEW-SHOT EXAMPLES:

User: "hello! how are you?"
{{
  "intent": "conversation",
  "complexity": "simple",
  "entities": {{"urls": [], "files": [], "apps": [], "queries": [], "dates": [], "locations": []}},
  "constraints": [],
  "ambiguity_score": 0.0,
  "confidence": 0.98,
  "reformulated_query": "User is greeting and asking how the assistant is doing.",
  "tool_hints": []
}}

User: "what's my CPU usage right now?"
{{
  "intent": "single_tool",
  "complexity": "simple",
  "entities": {{"urls": [], "files": [], "apps": [], "queries": [], "dates": [], "locations": []}},
  "constraints": ["real-time data needed"],
  "ambiguity_score": 0.05,
  "confidence": 0.95,
  "reformulated_query": "Check the current CPU usage percentage on this machine.",
  "tool_hints": ["system_info"]
}}

User: "search for upcoming hackathons near me and save the results to a text file"
{{
  "intent": "multi_step",
  "complexity": "complex",
  "entities": {{"urls": [], "files": ["hackathons.txt"], "apps": [], "queries": ["upcoming hackathons near me"], "dates": [], "locations": ["near user"]}},
  "constraints": ["save results to text file", "upcoming events only", "near user location"],
  "ambiguity_score": 0.15,
  "confidence": 0.92,
  "reformulated_query": "Search the web for upcoming hackathons near the user's location, then save the search results to a text file.",
  "tool_hints": ["web_search", "write_file"]
}}

User: "open notepad"
{{
  "intent": "single_tool",
  "complexity": "simple",
  "entities": {{"urls": [], "files": [], "apps": ["notepad"], "queries": [], "dates": [], "locations": []}},
  "constraints": [],
  "ambiguity_score": 0.05,
  "confidence": 0.96,
  "reformulated_query": "Open the Notepad application.",
  "tool_hints": ["open_app"]
}}

User: "visit github.com and take a screenshot"
{{
  "intent": "multi_step",
  "complexity": "complex",
  "entities": {{"urls": ["github.com"], "files": [], "apps": [], "queries": [], "dates": [], "locations": []}},
  "constraints": ["visit the URL first, then screenshot"],
  "ambiguity_score": 0.1,
  "confidence": 0.94,
  "reformulated_query": "Navigate to github.com in a browser, then take a screenshot of the page.",
  "tool_hints": ["browse_url", "take_screenshot"]
}}

User: "write a Python function to sort a list"
{{
  "intent": "conversation",
  "complexity": "simple",
  "entities": {{"urls": [], "files": [], "apps": [], "queries": [], "dates": [], "locations": []}},
  "constraints": ["Python language", "sorting a list"],
  "ambiguity_score": 0.1,
  "confidence": 0.93,
  "reformulated_query": "Write a Python function that sorts a list.",
  "tool_hints": []
}}

User: "read the file config.yaml and tell me what model is configured"
{{
  "intent": "single_tool",
  "complexity": "simple",
  "entities": {{"urls": [], "files": ["config.yaml"], "apps": [], "queries": [], "dates": [], "locations": []}},
  "constraints": ["need to read file contents", "extract model configuration info"],
  "ambiguity_score": 0.1,
  "confidence": 0.94,
  "reformulated_query": "Read the file config.yaml and identify which model is configured in it.",
  "tool_hints": ["read_file"]
}}

User: "do that thing from yesterday"
{{
  "intent": "clarification_needed",
  "complexity": "simple",
  "entities": {{"urls": [], "files": [], "apps": [], "queries": [], "dates": ["yesterday"], "locations": []}},
  "constraints": [],
  "ambiguity_score": 0.9,
  "confidence": 0.3,
  "reformulated_query": "User is referring to an unspecified action from yesterday. Need clarification on what they want.",
  "tool_hints": []
}}

User: "search the web for the latest news about AI and then copy the top headlines to my clipboard"
{{
  "intent": "multi_step",
  "complexity": "complex",
  "entities": {{"urls": [], "files": [], "apps": [], "queries": ["latest news about AI"], "dates": [], "locations": []}},
  "constraints": ["top headlines only", "copy to clipboard"],
  "ambiguity_score": 0.1,
  "confidence": 0.93,
  "reformulated_query": "Search the web for the latest AI news, extract the top headlines, and copy them to the clipboard.",
  "tool_hints": ["web_search", "clipboard"]
}}

User: "what do you think about Python vs JavaScript?"
{{
  "intent": "conversation",
  "complexity": "simple",
  "entities": {{"urls": [], "files": [], "apps": [], "queries": [], "dates": [], "locations": []}},
  "constraints": [],
  "ambiguity_score": 0.05,
  "confidence": 0.96,
  "reformulated_query": "User is asking for an opinion comparing Python and JavaScript.",
  "tool_hints": []
}}

User: "take a screenshot"
{{
  "intent": "single_tool",
  "complexity": "simple",
  "entities": {{"urls": [], "files": [], "apps": [], "queries": [], "dates": [], "locations": []}},
  "constraints": [],
  "ambiguity_score": 0.1,
  "confidence": 0.95,
  "reformulated_query": "Capture a screenshot of the current screen.",
  "tool_hints": ["take_screenshot"]
}}

User: "play some music"
{{
  "intent": "single_tool",
  "complexity": "simple",
  "entities": {{"urls": [], "files": [], "apps": [], "queries": [], "dates": [], "locations": []}},
  "constraints": [],
  "ambiguity_score": 0.3,
  "confidence": 0.85,
  "reformulated_query": "Start playing media/music on the system.",
  "tool_hints": ["media"]
}}

User: "look up the weather in Tokyo and email it to john@example.com"
{{
  "intent": "multi_step",
  "complexity": "complex",
  "entities": {{"urls": [], "files": [], "apps": [], "queries": ["weather in Tokyo"], "dates": [], "locations": ["Tokyo"]}},
  "constraints": ["send via email to john@example.com"],
  "ambiguity_score": 0.1,
  "confidence": 0.92,
  "reformulated_query": "Search for the current weather in Tokyo, then send the results via email to john@example.com.",
  "tool_hints": ["web_search", "notification"]
}}

User: "list all the files in the current directory, find any Python files, and run the main one"
{{
  "intent": "multi_step",
  "complexity": "complex",
  "entities": {{"urls": [], "files": [], "apps": [], "queries": [], "dates": [], "locations": []}},
  "constraints": ["current directory", "Python files only", "run the main file"],
  "ambiguity_score": 0.2,
  "confidence": 0.88,
  "reformulated_query": "List files in the current directory, identify Python files, and execute the main Python file.",
  "tool_hints": ["read_file", "run_code"]
}}

Now analyze this message:

{history_context}User: "{user_input}"
"""


# ---------------------------------------------------------------------------
# Understander
# ---------------------------------------------------------------------------

class Understander:
    """Stage 1 of the V3 pipeline — analyze and classify user input.

    Uses a single, focused LLM call to extract intent, entities,
    constraints, and complexity from the user's message. Produces
    a structured UnderstandingResult that downstream stages (Planner,
    Executor) can consume without re-interpreting the original text.

    Attributes:
        brain:   Brain instance for LLM calls.
        _router: Optional SemanticRouter for fast-path cross-checking.
    """

    # Confidence threshold — below this, we add router signal
    _LOW_CONFIDENCE = 0.5

    # Ambiguity threshold — above this, override intent to clarification
    _HIGH_AMBIGUITY = 0.6

    def __init__(self, brain: Brain, router=None) -> None:
        """Initialise the Understander.

        Args:
            brain:  Brain instance for LLM calls.
            router: Optional SemanticRouter for fast-path cross-checking.
                    If provided, its route() result is used as a secondary
                    signal when the LLM's confidence is low.
        """
        self.brain = brain
        self._router = router

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def understand(
        self,
        user_input: str,
        history: Optional[list[dict]] = None,
    ) -> UnderstandingResult:
        """Analyze the user's input and produce a structured understanding.

        This is a blocking call that makes ONE LLM request to classify
        and extract information from the user's message.

        Args:
            user_input: Raw text from the user.
            history:    Optional recent conversation history (last 3 turns).
                        Used to resolve pronouns and references.

        Returns:
            UnderstandingResult with all fields populated.
        """
        logger.debug("Understander.understand() | input: {!r}", user_input[:80])

        # Build the context from recent history
        history_context = self._format_history(history)

        # Build the prompt
        prompt = _UNDERSTAND_PROMPT.format(
            user_input=user_input,
            history_context=history_context,
        )

        # Make the LLM call (non-streaming, tools preset for low temp)
        raw = self._call_understand_llm(prompt)

        if not raw:
            logger.warning("Understander: LLM returned empty response")
            return self._fallback_understanding(user_input)

        # Parse the JSON response
        result = self._parse_response(raw, user_input)

        # Post-processing: regex-based entity enrichment
        result = self._enrich_entities(result, user_input)

        # Cross-check with SemanticRouter if available and confidence is low
        if self._router is not None and result.confidence < self._LOW_CONFIDENCE:
            result = self._cross_check_with_router(result, user_input)

        # Enforce ambiguity threshold
        if result.ambiguity_score > self._HIGH_AMBIGUITY:
            result.intent = "clarification_needed"

        logger.info(
            "Understood: intent={}, complexity={}, confidence={:.2f}, "
            "ambiguity={:.2f}, tool_hints={}, entities_count={}",
            result.intent, result.complexity, result.confidence,
            result.ambiguity_score, result.tool_hints,
            sum(len(v) for v in result.entities.values() if isinstance(v, list)),
        )

        return result

    # ------------------------------------------------------------------
    # LLM call
    # ------------------------------------------------------------------

    def _call_understand_llm(self, prompt: str) -> str:
        """Make a non-streaming LLM call for understanding.

        Uses the 'tools' preset (qwen3:8b, temp=0.1, think=False) for
        reliable JSON output.

        Args:
            prompt: The full understanding prompt with few-shot examples.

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
            logger.error("Understander LLM call failed: {}", exc)
            return ""

    # ------------------------------------------------------------------
    # Response parsing
    # ------------------------------------------------------------------

    def _parse_response(self, raw: str, user_input: str) -> UnderstandingResult:
        """Parse the LLM's JSON response into an UnderstandingResult.

        Uses a 4-level fallback strategy (same as brain.py):
          1. Direct JSON parse
          2. Strip markdown fences, then parse
          3. Extract embedded JSON object via regex
          4. Return fallback result

        Args:
            raw:        Raw LLM response string.
            user_input: Original user query (for fallback reformulation).

        Returns:
            Parsed UnderstandingResult.
        """
        text = raw.strip()
        data = None

        # Level 1: Direct JSON parse
        data = self._try_parse_json(text)

        # Level 2: Strip markdown fences
        if data is None:
            stripped = self._strip_fences(text)
            if stripped != text:
                data = self._try_parse_json(stripped)

        # Level 3: Extract embedded JSON object
        if data is None:
            match = re.search(r"\{[\s\S]*\}", text)
            if match:
                data = self._try_parse_json(match.group(0).strip())

        if data is None:
            logger.warning(
                "Understander: could not parse response JSON: {!r}",
                raw[:200],
            )
            return self._fallback_understanding(user_input)

        return self._build_result(data, user_input, raw)

    def _build_result(
        self,
        data: dict,
        user_input: str,
        raw: str,
    ) -> UnderstandingResult:
        """Build an UnderstandingResult from parsed JSON data.

        Handles missing/invalid fields gracefully by using defaults.

        Args:
            data:       Parsed JSON dict from the LLM.
            user_input: Original user query.
            raw:        Raw LLM response (stored for debugging).

        Returns:
            A validated UnderstandingResult.
        """
        # --- Intent ---
        intent = str(data.get("intent", "conversation")).lower().strip()
        if intent not in _VALID_INTENTS:
            logger.debug("Understander: remapping invalid intent '{}' → 'conversation'", intent)
            intent = "conversation"

        # --- Complexity ---
        complexity = str(data.get("complexity", "simple")).lower().strip()
        if complexity not in _VALID_COMPLEXITY:
            complexity = "complex" if intent == "multi_step" else "simple"

        # --- Entities ---
        raw_entities = data.get("entities", {})
        entities = {
            "urls": _safe_list(raw_entities.get("urls")),
            "files": _safe_list(raw_entities.get("files")),
            "apps": _safe_list(raw_entities.get("apps")),
            "queries": _safe_list(raw_entities.get("queries")),
            "dates": _safe_list(raw_entities.get("dates")),
            "locations": _safe_list(raw_entities.get("locations")),
        }

        # --- Constraints ---
        constraints = _safe_list(data.get("constraints"))

        # --- Scores ---
        ambiguity_score = _clamp(data.get("ambiguity_score", 0.5), 0.0, 1.0)
        confidence = _clamp(data.get("confidence", 0.5), 0.0, 1.0)

        # --- Reformulated query ---
        reformulated = str(data.get("reformulated_query", user_input)).strip()
        if not reformulated:
            reformulated = user_input

        # --- Tool hints ---
        tool_hints = _safe_list(data.get("tool_hints"))

        return UnderstandingResult(
            intent=intent,
            complexity=complexity,
            entities=entities,
            constraints=constraints,
            ambiguity_score=ambiguity_score,
            confidence=confidence,
            reformulated_query=reformulated,
            tool_hints=tool_hints,
            raw_response=raw,
        )

    # ------------------------------------------------------------------
    # Entity enrichment (regex post-processing)
    # ------------------------------------------------------------------

    def _enrich_entities(
        self,
        result: UnderstandingResult,
        user_input: str,
    ) -> UnderstandingResult:
        """Enrich entities using regex patterns for things the LLM might miss.

        Catches:
          - URLs (http/https/www patterns)
          - File paths (Windows/Unix patterns)
          - Common app names

        Args:
            result:     The current UnderstandingResult.
            user_input: Original user text.

        Returns:
            Updated UnderstandingResult with enriched entities.
        """
        text = user_input

        # URLs
        url_pattern = re.compile(
            r'https?://[^\s<>"\']+|www\.[^\s<>"\']+|\b[\w-]+\.(com|org|net|io|dev|ai|co)\b',
            re.IGNORECASE,
        )
        found_urls = url_pattern.findall(text) if isinstance(url_pattern.findall(text), list) else []
        # findall with groups returns tuples; we want full matches
        found_urls = [m.group(0) for m in url_pattern.finditer(text)]
        for url in found_urls:
            if url not in result.entities.get("urls", []):
                result.entities.setdefault("urls", []).append(url)

        # File paths — look for common extensions
        file_pattern = re.compile(
            r'[\w./\\-]+\.(?:py|txt|md|json|yaml|yml|csv|log|pdf|docx|xlsx|html|js|ts|css|xml|toml|cfg|ini|bat|sh|ps1)\b',
            re.IGNORECASE,
        )
        found_files = [m.group(0) for m in file_pattern.finditer(text)]
        for f in found_files:
            if f not in result.entities.get("files", []):
                result.entities.setdefault("files", []).append(f)

        return result

    # ------------------------------------------------------------------
    # SemanticRouter cross-check
    # ------------------------------------------------------------------

    def _cross_check_with_router(
        self,
        result: UnderstandingResult,
        user_input: str,
    ) -> UnderstandingResult:
        """Cross-check understanding with SemanticRouter when confidence is low.

        If the router suggests tool usage but the LLM said "conversation",
        or vice versa, we adjust based on the router's signal.

        Args:
            result:     Current UnderstandingResult.
            user_input: Original user text.

        Returns:
            Potentially adjusted UnderstandingResult.
        """
        try:
            route = self._router.route(user_input)  # type: ignore[union-attr]
        except Exception as exc:  # noqa: BLE001
            logger.debug("Router cross-check failed: {}", exc)
            return result

        logger.debug(
            "Router cross-check: mode={}, tools={}, LLM intent={}",
            route.mode, route.tools[:3], result.intent,
        )

        # Case 1: LLM says "conversation" but router found matching tools
        if result.intent == "conversation" and route.mode == "tools" and route.tools:
            logger.info(
                "Cross-check override: conversation → single_tool "
                "(router matched tools: {})",
                route.tools[:3],
            )
            result.intent = "single_tool"
            result.complexity = "simple"
            # Add router's tool suggestions as hints
            for tool in route.tools:
                if tool not in result.tool_hints:
                    result.tool_hints.append(tool)

        # Case 2: LLM says tool-related but router says chat/code/reason
        elif result.intent in ("single_tool", "multi_step") and route.mode in ("chat", "code", "reason"):
            # Only override if the router is very confident (no tools matched at all)
            if not route.tools:
                logger.info(
                    "Cross-check override: {} → conversation (router mode={})",
                    result.intent, route.mode,
                )
                result.intent = "conversation"
                result.complexity = "simple"
                result.tool_hints = []

        # Case 3: Add router's multi-step hint if our LLM missed it
        if route.is_multi_step and result.intent == "single_tool":
            result.intent = "multi_step"
            result.complexity = "complex"

        return result

    # ------------------------------------------------------------------
    # Fallback
    # ------------------------------------------------------------------

    def _fallback_understanding(self, user_input: str) -> UnderstandingResult:
        """Produce a safe fallback UnderstandingResult when parsing fails.

        Falls back to "conversation" intent so the user at least gets
        a chat response instead of an error.

        Args:
            user_input: Original user text.

        Returns:
            A conservative UnderstandingResult.
        """
        logger.debug("Understander: using fallback understanding for: {!r}", user_input[:60])
        return UnderstandingResult(
            intent="conversation",
            complexity="simple",
            entities={
                "urls": [], "files": [], "apps": [],
                "queries": [], "dates": [], "locations": [],
            },
            constraints=[],
            ambiguity_score=0.5,
            confidence=0.3,
            reformulated_query=user_input,
            tool_hints=[],
            raw_response="",
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _format_history(history: Optional[list[dict]]) -> str:
        """Format recent conversation history for the understand prompt.

        Keeps only the last 3 exchanges (6 messages) to limit context
        while providing enough for pronoun resolution.

        Args:
            history: Full conversation history (may be None or empty).

        Returns:
            Formatted string of recent turns, or empty string.
        """
        if not history:
            return ""

        # Take last 6 messages (3 exchanges)
        recent = history[-6:]
        lines = []
        for msg in recent:
            role = msg.get("role", "user").capitalize()
            content = msg.get("content", "")
            # Truncate very long messages to keep context manageable
            if len(content) > 200:
                content = content[:200] + "..."
            lines.append(f"{role}: {content}")

        return "\n".join(lines) + "\n\n"

    @staticmethod
    def _try_parse_json(text: str) -> Optional[dict]:
        """Attempt to parse text as JSON, returning None on failure.

        Args:
            text: String to parse.

        Returns:
            Parsed dict, or None if parsing fails.
        """
        try:
            data = json.loads(text)
            return data if isinstance(data, dict) else None
        except (json.JSONDecodeError, ValueError):
            return None

    @staticmethod
    def _strip_fences(text: str) -> str:
        """Strip markdown code fences from LLM output.

        Handles both ```json and plain ``` fences.

        Args:
            text: Text that might be wrapped in code fences.

        Returns:
            Text with fences removed.
        """
        lines = text.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip()


# ---------------------------------------------------------------------------
# Module-level helpers
# ---------------------------------------------------------------------------

def _safe_list(value) -> list:
    """Convert a value to a list of strings, safely.

    Handles None, lists, strings, and other types.

    Args:
        value: Any value from parsed JSON.

    Returns:
        A list (possibly empty).
    """
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    if isinstance(value, str):
        return [value]
    return []


def _clamp(value, low: float, high: float) -> float:
    """Clamp a numeric value to [low, high].

    Args:
        value: Value to clamp (may be non-numeric).
        low:   Minimum value.
        high:  Maximum value.

    Returns:
        Clamped float.
    """
    try:
        v = float(value)
    except (TypeError, ValueError):
        return (low + high) / 2  # midpoint as safe default
    return max(low, min(high, v))
