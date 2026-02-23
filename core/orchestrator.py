"""
core/orchestrator.py — V3 four-stage orchestration pipeline.

The Orchestrator is Dayzee's 'manager'. It drives every user request
through a focused 4-stage pipeline:

  1. UNDERSTAND  — classify intent, extract entities, reformulate query
  2. PLAN        — select relevant tools, build a validated execution plan
  3. EXECUTE     — run each step via Act/Observe/Reflect
  4. RESPOND     — compose a natural-language answer from tool outputs

Fast paths let simple queries skip expensive stages:
  - conversation  → brain.chat() directly  (0 tool calls)
  - clarification → ask the user           (0 tool calls)
  - single_tool   → plan 1 step → execute → respond
  - code / reason → brain.chat(mode=…)     (0 tool calls)

Usage:
    from core.config import load_config
    from core.brain import Brain
    from core.orchestrator import Orchestrator

    cfg = load_config()
    brain = Brain(cfg)
    orch = Orchestrator(cfg, brain)
    orch.set_tools(tools)
    orch.init_router()

    for token in orch.run("search hackathons and save to file"):
        print(token, end="", flush=True)
"""

from __future__ import annotations

from enum import Enum
from typing import Generator

from loguru import logger

from core.brain import Brain
from core.config import DayzeeConfig
from core.executor import Executor, ExecutionResult
from core.planner import Planner, ExecutionPlan
from core.semantic_router import SemanticRouter, RouteResult
from core.script_runner import ScriptRunner, ScriptResult
from core.tool_proxy import ToolProxyGenerator
from core.understand import Understander, UnderstandingResult
from tools.registry import Tier


# ---------------------------------------------------------------------------
# Intent categories  (kept for logging + backward-compatible API surface)
# ---------------------------------------------------------------------------

class Intent(str, Enum):
    """High-level categories of user requests.

    Intent classification is now handled by the Understander (Stage 1).
    This enum is used for logging, metrics, and backward compatibility.
    """

    CHAT = "chat"
    REASON = "reason"
    CODE = "code"
    FILE = "file"
    SYSTEM = "system"
    WEB = "web"
    RUN_CODE = "run_code"
    APP_CONTROL = "app_control"
    WINDOW = "window"
    CLIPBOARD = "clipboard"
    KEYBOARD = "keyboard"
    MEDIA = "media"
    SCREENSHOT = "screenshot"
    NOTIFICATION = "notification"
    BROWSER = "browser"
    UNKNOWN = "unknown"


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

class Orchestrator:
    """Manage the full lifecycle of a user request via 4-stage pipeline.

    V3 architecture:
      1. Understander  — intent + entities + complexity from 1 LLM call
      2. Planner       — focused plan with only relevant tool schemas
      3. Executor      — Act/Observe/Reflect per step with error recovery
      4. Responder     — LLM composes answer from tool outputs

    Attributes:
        config:        Root DayzeeConfig.
        brain:         Brain instance for LLM calls.
        _tools:        Registered tool executor (set via set_tools).
        _memory:       Conversation memory instance (set via set_memory).
        _vector_store: ChromaDB vector store for RAG (set via set_vector_store).
        _router:       SemanticRouter for embedding-based fast-path signal.
        _planner:      Planner for execution plan generation.
        _executor:     Executor for Act/Observe/Reflect tool execution.
        _understander: Understander for intent/entity classification.
    """

    MAX_REACT_ITERATIONS = 6  # Hard cap for fallback ReAct loop

    def __init__(self, config: DayzeeConfig, brain: Brain) -> None:
        """Initialise the Orchestrator.

        Args:
            config: Loaded DayzeeConfig.
            brain:  Initialised Brain instance.
        """
        self.config = config
        self.brain = brain
        self._tools = None
        self._memory = None
        self._vector_store = None
        self._project_context = None
        self._permission_gate = None
        self._router: SemanticRouter | None = None
        self._planner: Planner | None = None
        self._executor: Executor | None = None
        self._script_runner: ScriptRunner | None = None
        self._understander: Understander | None = None

    # ------------------------------------------------------------------
    # Boot-time initialisation
    # ------------------------------------------------------------------

    def init_router(self) -> None:
        """Initialise all V3 pipeline components.

        Must be called AFTER set_tools() — needs the tool registry to
        embed tool descriptions and create the Executor.
        """
        if self._tools is None:
            logger.warning("init_router() called before set_tools(); pipeline will have no tools")

        self._router = SemanticRouter(self.config)
        if self._tools is not None:
            self._router.index_tools(self._tools)
            self._planner = Planner(self.brain, self._tools)
            self._executor = Executor(self._tools)
            self._understander = Understander(self.brain, router=self._router)
            logger.info("Orchestrator V3: Understander + Planner + Executor initialised ({} tools)",
                        len(self._tools.list_tools()))
        else:
            logger.warning("Orchestrator V3: pipeline initialised WITHOUT tools")

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def run(self, user_input: str) -> Generator[str, None, None]:
        """Process a user message through the V3 4-stage pipeline.

        Flow:
          1. Retrieve memory/RAG context.
          2. UNDERSTAND — classify intent, extract entities, reformulate.
          3. Fast-path check (conversation / clarification / code / reason).
          4. PLAN — build execution plan from understanding.
          5. EXECUTE — Act/Observe/Reflect per step.
          6. RESPOND — compose natural-language answer from results.
          7. Persist to memory.

        Args:
            user_input: Raw text from the user.

        Yields:
            String tokens forming the assistant's response.
        """
        logger.debug("Orchestrator.run() | input: {!r}", user_input[:80])

        # Build message history from memory
        history: list[dict] = []
        if self._memory is not None:
            try:
                recent = self._memory.get_recent(n=10)
                history = [{"role": m["role"], "content": m["content"]} for m in recent]
            except Exception as exc:  # noqa: BLE001
                logger.warning("Memory retrieval failed: {}", exc)

        # RAG: inject relevant context from vector store
        rag_context = self._retrieve_rag_context(user_input)
        if rag_context:
            augmented_input = f"{rag_context}\n\nUser question: {user_input}"
        else:
            augmented_input = user_input

        history.append({"role": "user", "content": augmented_input})

        # ----------------------------------------------------------
        # Stage 1: UNDERSTAND
        # ----------------------------------------------------------
        understanding: UnderstandingResult | None = None
        if self._understander is not None:
            try:
                understanding = self._understander.understand(user_input, history)
                logger.info(
                    "Stage 1 [Understand]: intent={}, complexity={}, confidence={:.2f}, hints={}",
                    understanding.intent, understanding.complexity,
                    understanding.confidence, understanding.tool_hints[:3],
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Understander failed (falling back to router): {}", exc)

        # ----------------------------------------------------------
        # Fast paths (skip Plan + Execute when not needed)
        # ----------------------------------------------------------
        response_tokens = list(self._fast_path_or_full_pipeline(
            understanding, user_input, history,
        ))

        response_text = "".join(response_tokens)

        # Persist exchange
        if self._memory is not None:
            try:
                self._memory.add("user", user_input)
                self._memory.add("assistant", response_text)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Memory persistence failed: {}", exc)

        # Auto-detect user preferences and store in vector memory
        self._detect_and_store_preference(user_input)

        yield from iter(response_tokens)

    # ------------------------------------------------------------------
    # V3 pipeline dispatch
    # ------------------------------------------------------------------

    def _fast_path_or_full_pipeline(
        self,
        understanding: UnderstandingResult | None,
        user_input: str,
        history: list[dict],
    ) -> Generator[str, None, None]:
        """Route through fast paths or the full plan→execute→respond pipeline.

        Fast paths (bypass planning + execution):
          - conversation  → brain.chat()
          - clarification → ask user for more info
          - code          → brain.chat(mode="code")
          - reason        → brain.think()

        Full pipeline:
          - single_tool or multi_step → plan → execute → respond

        Args:
            understanding: Stage 1 result (may be None if Understander failed).
            user_input:    Original user query.
            history:       Conversation history including current user turn.

        Yields:
            Response tokens.
        """
        # If Understander produced a result, use intent-based routing
        if understanding is not None and understanding.confidence >= 0.4:
            intent = understanding.intent

            # --- Conversation fast path ---
            if intent == "conversation":
                logger.debug("Fast path: conversation → brain.chat()")
                yield from self.brain.chat(history, mode="chat")
                return

            # --- Clarification fast path ---
            if intent == "clarification_needed":
                logger.debug("Fast path: clarification_needed → asking user")
                clarification = (
                    understanding.reformulated_query
                    or "Could you clarify what you'd like me to do?"
                )
                yield clarification
                return

            # --- Code fast path ---
            if self._is_code_intent(understanding):
                logger.debug("Fast path: code → brain.chat(mode='code')")
                yield from self.brain.chat(history, mode="code")
                return

            # --- Reason fast path ---
            if self._is_reason_intent(understanding):
                logger.debug("Fast path: reason → brain.think()")
                yield from self.brain.think(user_input)
                return

            # --- Tool intents: single_tool or multi_step ---
            if intent in ("single_tool", "multi_step"):
                # Script mode for complex multi-step queries
                if (intent == "multi_step"
                        and understanding.complexity == "complex"
                        and self._should_use_script_mode(understanding)):
                    logger.debug("Dispatch: multi_step+complex → Script mode")
                    script_result = self._execute_script_mode(user_input, history)
                    if script_result is not None:
                        yield from script_result
                        return
                    logger.debug("Script mode failed, falling back to Plan+Execute")

                # Full pipeline: Plan → Execute → Respond
                yield from self._plan_execute_respond(understanding, user_input, history)
                return

        # ----------------------------------------------------------
        # Fallback: Understander unavailable or low confidence
        # Use SemanticRouter (V2 compat) to decide dispatch
        # ----------------------------------------------------------
        logger.debug("Understander unavailable or low confidence — using router fallback")

        if self._router is not None:
            route = self._router.route(user_input)
        else:
            # No router: use keyword fallback
            intent_enum = self._keyword_classify_intent(user_input)
            route = self._intent_to_route(intent_enum)

        logger.debug("Router fallback: mode={}, tools={}, multi_step={}",
                      route.mode, route.tools[:3], route.is_multi_step)

        if route.mode == "reason":
            yield from self.brain.think(user_input)
            return

        if route.mode == "code":
            yield from self.brain.chat(history, mode="code")
            return

        if route.mode == "chat":
            yield from self.brain.chat(history, mode="chat")
            return

        # mode == "tools" — build a minimal understanding and run pipeline
        if route.mode == "tools" and self._planner is not None:
            # Create a minimal UnderstandingResult from router info
            fallback_understanding = UnderstandingResult(
                intent="multi_step" if route.is_multi_step else "single_tool",
                complexity="complex" if route.is_multi_step else "simple",
                reformulated_query=user_input,
                tool_hints=route.tools[:5],
                confidence=0.3,
            )
            yield from self._plan_execute_respond(fallback_understanding, user_input, history)
            return

        # ReAct loop (last resort — no planner available)
        if self._tools is not None:
            yield from self._react_loop(user_input, history)
            return

        # Ultimate fallback: just chat
        yield from self.brain.chat(history, mode="chat")

    # ------------------------------------------------------------------
    # V3 Stages 2-4: Plan → Execute → Respond
    # ------------------------------------------------------------------

    def _plan_execute_respond(
        self,
        understanding: UnderstandingResult,
        user_input: str,
        history: list[dict],
    ) -> Generator[str, None, None]:
        """Run Stages 2-4 of the V3 pipeline.

        Stage 2 (Plan):    Build an ExecutionPlan from the UnderstandingResult.
        Stage 3 (Execute): Run each step via Act/Observe/Reflect.
        Stage 4 (Respond): Compose a natural-language answer from results.

        Args:
            understanding: Stage 1 result.
            user_input:    Original query.
            history:       Conversation history.

        Yields:
            Response tokens.
        """
        if self._planner is None or self._executor is None:
            logger.warning("Planner or Executor not initialised — falling back to chat")
            yield from self.brain.chat(history, mode="chat")
            return

        # ----------------------------------------------------------
        # Stage 2: PLAN
        # ----------------------------------------------------------
        try:
            plan = self._planner.plan(understanding, original_query=user_input)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Planner failed: {} — falling back to chat", exc)
            yield from self.brain.chat(history, mode="chat")
            return

        if not plan.steps:
            logger.debug("Planner returned empty plan → brain.chat()")
            yield from self.brain.chat(history, mode="chat")
            return

        logger.info(
            "Stage 2 [Plan]: {} step(s), summary={!r}",
            len(plan.steps), plan.summary[:60],
        )

        # ----------------------------------------------------------
        # Stage 3: EXECUTE
        # ----------------------------------------------------------
        try:
            exec_result = self._executor.execute(plan)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Executor failed: {} — falling back to chat", exc)
            yield from self.brain.chat(history, mode="chat")
            return

        logger.info(
            "Stage 3 [Execute]: {}/{} steps succeeded, {:.0f}ms total",
            sum(1 for r in exec_result.step_results if r.succeeded),
            len(exec_result.step_results),
            exec_result.total_duration_ms,
        )

        # ----------------------------------------------------------
        # Stage 4: RESPOND
        # ----------------------------------------------------------
        yield from self._compose_response(exec_result, user_input, history)

    # ------------------------------------------------------------------
    # Stage 4: Response composition
    # ------------------------------------------------------------------

    def _compose_response(
        self,
        exec_result: ExecutionResult,
        user_input: str,
        history: list[dict],
    ) -> Generator[str, None, None]:
        """Compose a natural-language response from execution results.

        Uses one final brain.chat() call with the execution summary
        injected into the conversation. The LLM sees ONLY the tool
        outputs, not the original tool schemas — keeping the prompt lean.

        Args:
            exec_result: Structured results from Stage 3.
            user_input:  Original user query.
            history:     Conversation history.

        Yields:
            Response tokens.
        """
        summary = exec_result.summary_block

        # If all steps failed, include a hint for the LLM
        if not exec_result.all_succeeded:
            failed_count = sum(1 for r in exec_result.step_results if not r.succeeded)
            total_count = len(exec_result.step_results)
            summary += (
                f"\n\nNote: {failed_count}/{total_count} step(s) failed. "
                "Explain what succeeded, what failed, and suggest alternatives."
            )

        respond_history = list(history)
        respond_history.append({
            "role": "user",
            "content": (
                f"I executed the following actions for the user's request:\n\n"
                f"{summary}\n\n"
                f"Original request: {user_input}\n\n"
                f"Now provide a clear, helpful response to the user based on the results above. "
                f"Be concise and refer to the data directly."
            ),
        })

        logger.debug("Stage 4 [Respond]: composing answer from {} step result(s)",
                      len(exec_result.step_results))
        yield from self.brain.chat(respond_history, mode="chat")

    # ------------------------------------------------------------------
    # Intent helper methods
    # ------------------------------------------------------------------

    @staticmethod
    def _is_code_intent(understanding: UnderstandingResult) -> bool:
        """Check if the understanding suggests a code-generation task."""
        code_hints = {"code", "code_runner", "run_code", "write_code", "debug"}
        if any(h in code_hints for h in understanding.tool_hints):
            return True
        # Check reformulated query for code patterns
        q = understanding.reformulated_query.lower()
        return any(kw in q for kw in (
            "write a function", "debug this", "fix the code",
            "write code", "implement", "refactor",
        ))

    @staticmethod
    def _is_reason_intent(understanding: UnderstandingResult) -> bool:
        """Check if the understanding suggests a reasoning/analysis task."""
        q = understanding.reformulated_query.lower()
        return any(kw in q for kw in (
            "think through", "step by step", "analyze",
            "explain why", "reason about", "pros and cons",
        ))

    def _intent_to_route(self, intent: Intent) -> RouteResult:
        """Convert a keyword-classified Intent to a RouteResult for dispatch.

        Used as a fallback when the SemanticRouter is not available.

        Args:
            intent: Classified Intent enum value.

        Returns:
            A RouteResult compatible with _dispatch().
        """
        tool_intents = {
            Intent.FILE, Intent.SYSTEM, Intent.WEB, Intent.RUN_CODE,
            Intent.APP_CONTROL, Intent.WINDOW, Intent.CLIPBOARD,
            Intent.KEYBOARD, Intent.MEDIA, Intent.SCREENSHOT,
            Intent.NOTIFICATION, Intent.BROWSER,
        }
        if intent in tool_intents:
            return RouteResult(mode="tools", tools=[], is_multi_step=False)
        if intent == Intent.REASON:
            return RouteResult(mode="reason")
        if intent == Intent.CODE:
            return RouteResult(mode="code")
        return RouteResult(mode="chat")

    def classify_intent(self, user_input: str) -> Intent:
        """Public API for intent classification (backward compatible).

        Uses semantic routing if available, falls back to keyword heuristics.

        Args:
            user_input: The raw user message.

        Returns:
            An Intent enum value.
        """
        if self._router is not None:
            route = self._router.route(user_input)
            return self._route_to_intent(route)
        return self._keyword_classify_intent(user_input)

    @staticmethod
    def _route_to_intent(route: RouteResult) -> Intent:
        """Convert a RouteResult back to an Intent enum (for logging / compat).

        Args:
            route: The RouteResult from the SemanticRouter.

        Returns:
            Best-matching Intent enum value.
        """
        if route.mode == "reason":
            return Intent.REASON
        if route.mode == "code":
            return Intent.CODE
        if route.mode == "chat":
            return Intent.CHAT
        # mode == "tools" — guess intent from tool names
        if route.tools:
            first = route.tools[0]
            _TOOL_INTENT_MAP = {
                "read_file": Intent.FILE, "write_file": Intent.FILE,
                "list_directory": Intent.FILE,
                "web_search": Intent.WEB, "browse_url": Intent.BROWSER,
                "browse_search": Intent.BROWSER, "browse_extract": Intent.BROWSER,
                "browse_click": Intent.BROWSER, "browse_fill": Intent.BROWSER,
                "browse_screenshot": Intent.BROWSER,
                "run_code": Intent.RUN_CODE, "open_app": Intent.APP_CONTROL,
                "system_info": Intent.SYSTEM, "monitor_system": Intent.SYSTEM,
                "list_windows": Intent.WINDOW, "focus_window": Intent.WINDOW,
                "read_clipboard": Intent.CLIPBOARD, "write_clipboard": Intent.CLIPBOARD,
                "keyboard_type": Intent.KEYBOARD, "press_hotkey": Intent.KEYBOARD,
                "play_pause_media": Intent.MEDIA, "set_volume": Intent.MEDIA,
                "take_screenshot": Intent.SCREENSHOT,
                "send_notification": Intent.NOTIFICATION,
            }
            return _TOOL_INTENT_MAP.get(first, Intent.UNKNOWN)
        return Intent.UNKNOWN

    def _keyword_classify_intent(self, user_input: str) -> Intent:
        """Classify intent using keyword heuristics (V1 fallback).

        Used when the SemanticRouter is not available (e.g. embedding
        model not running).

        Args:
            user_input: The raw user message.

        Returns:
            An Intent enum value.
        """
        text = user_input.lower()

        # ---- Keyword heuristics (fastest path, no LLM call) ----

        # Clipboard (checked early — "what's in my clipboard" would otherwise
        # hit the file heuristic via the "what's in" keyword)
        clipboard_kw = ("clipboard", "paste from clipboard", "copy to clipboard",
                        "read clipboard", "what's in my clipboard",
                        "what did i copy", "write to clipboard")
        if any(k in text for k in clipboard_kw):
            return Intent.CLIPBOARD

        # File ops: any mention of reading/writing/listing a file/directory
        file_kw = ("read file", "read the file", "write file", "write to file",
                   "list dir", "list files", "list the files", "show file",
                   "open file", "contents of", "what's in", "look at the file",
                   "what does the file", "show me the file", "print the file",
                   "what is in")
        # Also: if message contains a filename-like token (.py, .txt, .md, .json, .yaml)
        has_filename = any(ext in text for ext in (".py", ".txt", ".md", ".json", ".yaml", ".csv", ".log"))
        file_action = any(k in text for k in ("read", "write", "list", "show", "open", "look at"))
        if any(k in text for k in file_kw) or (has_filename and file_action):
            return Intent.FILE

        system_kw = ("cpu", "ram usage", "memory usage", "disk space", "gpu usage",
                     "vram", "system info", "how much ram", "how much memory",
                     "what's my cpu", "system resources", "resource usage")
        if any(k in text for k in system_kw):
            return Intent.SYSTEM

        code_kw = ("write a function", "debug this", "fix the code", "write code",
                   "python function", "implement", "refactor", "write a script",
                   "write a class", "the bug is", "syntax error")
        if any(k in text for k in code_kw):
            return Intent.CODE

        run_kw = ("run this", "execute this", "run the script", "run code",
                  "run this code", "execute code")
        if any(k in text for k in run_kw):
            return Intent.RUN_CODE

        web_kw = (
            "search the web", "search web", "web search", "websearch",
            "look up online", "find online", "google",
            "what is the latest", "current news", "search for",
            "find hackathons", "upcoming hackathons",
        )
        if any(k in text for k in web_kw):
            return Intent.WEB

        # Compound workflow: search + save/write to notepad/clipboard.
        # Route to tool loop via WEB so ReAct can chain multiple tool calls.
        has_search_intent = any(k in text for k in (
            "search", "websearch", "web search", "look up", "find online", "google"
        ))
        has_save_intent = any(k in text for k in (
            "save", "write down", "put in", "copy"
        ))
        has_note_target = any(k in text for k in (
            "notepad", "notes", "clipboard"
        ))
        if has_search_intent and has_save_intent and has_note_target:
            return Intent.WEB

        app_kw = ("open ", "launch ", "close ", "start ", "kill ")
        app_targets = ("chrome", "firefox", "notepad", "spotify", "vscode",
                       "terminal", "explorer", "the app")
        if any(k in text for k in app_kw) and any(t in text for t in app_targets):
            return Intent.APP_CONTROL

        # Phase 5 intents --------------------------------------------------

        browser_kw = ("browse to", "browse url", "open this url", "open the url",
                      "visit website", "visit this website", "visit this site",
                      "visit site", "go to this website", "go to website",
                      "open website", "open the page", "open this page",
                      "scrape this page", "scrape the page", "scrape url",
                      "extract from page", "read this page", "read this website",
                      "fill the form", "fill this form", "click the button",
                      "navigate to", "load this page", "load the page")
        if any(k in text for k in browser_kw):
            return Intent.BROWSER

        window_kw = ("list windows", "show windows", "focus window",
                     "switch to window", "resize window", "move window",
                     "minimize window", "maximize window", "active window",
                     "bring window", "window to front")
        if any(k in text for k in window_kw):
            return Intent.WINDOW

        keyboard_kw = ("type ", "press key", "press hotkey", "key combo",
                       "keyboard shortcut", "click at", "mouse position",
                       "move mouse", "scroll up", "scroll down",
                       "ctrl+", "alt+", "simulate typing")
        if any(k in text for k in keyboard_kw):
            return Intent.KEYBOARD

        media_kw = ("play music", "pause music", "next track", "next song",
                    "previous track", "previous song", "play pause",
                    "set volume", "volume up", "volume down", "mute",
                    "unmute", "what volume", "media play", "media next")
        if any(k in text for k in media_kw):
            return Intent.MEDIA

        screenshot_kw = ("screenshot", "screen capture", "take a screenshot",
                         "capture screen", "screen size", "screen resolution",
                         "find on screen", "locate on screen")
        if any(k in text for k in screenshot_kw):
            return Intent.SCREENSHOT

        notification_kw = ("send notification", "notify me", "toast notification",
                           "set a timer", "set timer", "remind me in",
                           "alert me", "desktop notification")
        if any(k in text for k in notification_kw):
            return Intent.NOTIFICATION

        # ------------------------------------------------------------------

        reason_kw = ("think through", "step by step", "analyze", "analyse",
                     "explain why", "reason about", "pros and cons")
        if any(k in text for k in reason_kw):
            return Intent.REASON

        return Intent.CHAT

    def set_tools(self, tool_registry) -> None:
        """Attach a ToolRegistry so the agent loop can execute tools.

        Args:
            tool_registry: A ToolRegistry instance from tools/registry.py.
        """
        self._tools = tool_registry

    def set_memory(self, memory) -> None:
        """Attach a ConversationMemory so context is available across turns.

        Args:
            memory: A ConversationMemory instance from memory/conversation.py.
        """
        self._memory = memory

    def set_vector_store(self, vector_store) -> None:
        """Attach a VectorStore for RAG context retrieval.

        Args:
            vector_store: A VectorStore instance from memory/vector_store.py.
        """
        self._vector_store = vector_store

    def set_project_context(self, project_context) -> None:
        """Attach a ProjectContext for project-aware behaviour.

        Args:
            project_context: A ProjectContext instance from memory/project_context.py.
        """
        self._project_context = project_context

    def set_permission_gate(self, gate) -> None:
        """Attach a PermissionGate for script-mode batch confirmation.

        Args:
            gate: A PermissionGate instance from security/permissions.py.
        """
        self._permission_gate = gate

    # ------------------------------------------------------------------
    # Internal: RAG context retrieval
    # ------------------------------------------------------------------

    def _detect_and_store_preference(self, user_input: str) -> None:
        """Auto-detect preference statements and store them in vector memory.

        Looks for patterns like "remember that I prefer...",
        "my favourite is...", "I always want...", etc.

        Args:
            user_input: The raw user message.
        """
        if self._vector_store is None:
            return

        text = user_input.lower()
        preference_triggers = (
            "remember that",
            "i prefer",
            "i always want",
            "my favorite",
            "my favourite",
            "i like to use",
            "i usually",
            "please always",
            "always use",
            "default to",
            "don't forget that",
        )

        if any(trigger in text for trigger in preference_triggers):
            try:
                self._vector_store.add(
                    "user_notes",
                    user_input,
                    metadata={"source": "preference", "type": "auto_detected"},
                )
                logger.info("Auto-stored user preference: {!r}", user_input[:60])
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to store preference: {}", exc)

    def _retrieve_rag_context(self, user_input: str) -> str:
        """Query the vector store for relevant context to inject into the prompt.

        Searches `user_notes` and `project_files` collections, merges the
        top results, and formats them as a context block.

        Args:
            user_input: The raw user message.

        Returns:
            A formatted context string, or "" if nothing relevant found.
        """
        if self._vector_store is None:
            return ""

        snippets: list[str] = []

        for collection in ("user_notes", "project_files"):
            try:
                results = self._vector_store.search(collection, user_input, n=3)
                for r in results:
                    # Only include results with reasonable similarity
                    # ChromaDB L2 distance: lower is better; ~1.5 is a loose threshold
                    if r["distance"] < 1.5:
                        source = r["metadata"].get("source", collection)
                        snippets.append(f"[{source}] {r['text']}")
            except Exception as exc:  # noqa: BLE001
                logger.warning("RAG search in '{}' failed: {}", collection, exc)

        # Inject project context if available
        if self._project_context is not None:
            try:
                project_greeting = self._project_context.greeting()
                if project_greeting:
                    snippets.insert(0, f"[project context] {project_greeting}")
            except Exception as exc:  # noqa: BLE001
                logger.warning("Project context retrieval failed: {}", exc)

        if not snippets:
            return ""

        context = "\n---\n".join(snippets)
        return (
            "Relevant context from memory (use if helpful, ignore if not):\n"
            f"{context}"
        )

    # ------------------------------------------------------------------
    # Internal: Script mode (programmatic tool calling)
    # ------------------------------------------------------------------

    def _should_use_script_mode(
        self,
        understanding: UnderstandingResult,
    ) -> bool:
        """Decide whether to use script mode for this query.

        Script mode (programmatic tool calling via generated Python script)
        is used when the Understander classifies the query as multi_step
        AND complex, AND the user hasn't disabled it.

        Args:
            understanding: Stage 1 result from the Understander.

        Returns:
            True if script mode should be attempted.
        """
        if self._tools is None:
            return False

        # Global kill switch from config
        if not self.config.script_mode.enabled:
            return False

        # Primary signal: Understander classification
        if understanding.confidence >= 0.5:
            if understanding.intent == "multi_step" and understanding.complexity == "complex":
                logger.debug(
                    "Script mode: Understander says multi_step+complex (confidence={:.2f})",
                    understanding.confidence,
                )
                return True

        return False

    def _execute_script_mode(
        self,
        user_input: str,
        history: list[dict],
    ) -> Generator[str, None, None] | None:
        """Attempt to execute a query using programmatic tool calling.

        Full flow:
          1. Get tool stubs from registry.
          2. Ask Brain to generate a Python script.
          3. Execute via ScriptRunner.
          4. If successful, stream the final answer using the script output.
          5. If failed and retryable, retry once.
          6. If still failed, return None to fall back to direct planner.

        Args:
            user_input: Original user query.
            history:    Conversation history.

        Returns:
            A generator of response tokens, or None if script mode failed.
        """
        if self._tools is None:
            return None

        # Initialise ScriptRunner on demand — using config values
        if self._script_runner is None:
            sm = self.config.script_mode
            self._script_runner = ScriptRunner(
                self._tools,
                timeout=sm.timeout,
                max_retries=sm.max_retries,
                max_tier=Tier(sm.max_tier),
                excluded_tools=set(sm.excluded_tools),
                max_script_lines=sm.max_script_lines,
            )

        # Get typed tool stubs for the LLM prompt
        try:
            tool_stubs = self._tools.get_tool_stubs()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Script mode: failed to get tool stubs: {}", exc)
            return None

        # Ask the LLM to generate a script
        logger.debug("Script mode: generating script for: {!r}", user_input[:80])
        try:
            script_code = self.brain.generate_script(
                task=user_input,
                tool_stubs=tool_stubs,
                history=history,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Script mode: script generation failed: {}", exc)
            return None

        if not script_code:
            logger.debug("Script mode: LLM returned no script")
            return None

        logger.debug("Script mode: generated script ({} chars)", len(script_code))

        # Pre-scan for HIGH-tier tools and batch-confirm if needed
        if self._permission_gate is not None:
            high_tools = self._script_runner.pre_scan_high_tier_tools(script_code)
            if high_tools:
                tool_names = [t[0] for t in high_tools]
                tier_names = [t[1] for t in high_tools]
                logger.debug("Script mode: found {} restricted tool(s): {}", len(high_tools), tool_names)
                if not self._permission_gate.batch_confirm_tools(tool_names, tier_names):
                    logger.info("Script mode: user denied batch confirmation — falling back to planner")
                    self._permission_gate.clear_pre_approved()
                    return None

        # Execute the script
        result = self._script_runner.execute(script_code)

        # Clean up pre-approvals after execution
        if self._permission_gate is not None:
            self._permission_gate.clear_pre_approved()

        # Retry once if failed and retryable
        if not result.success and self._script_runner.can_retry(result):
            logger.debug("Script mode: retrying after error: {}", result.error[:100])
            retry_task = (
                f"{user_input}\n\n"
                f"PREVIOUS ATTEMPT FAILED with error:\n{result.error}\n\n"
                "Fix the error and try again."
            )
            try:
                retry_code = self.brain.generate_script(
                    task=retry_task,
                    tool_stubs=tool_stubs,
                    history=history,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Script mode: retry generation failed: {}", exc)
                return None

            if retry_code:
                # Batch-confirm HIGH tools in retry script too
                if self._permission_gate is not None:
                    high_tools = self._script_runner.pre_scan_high_tier_tools(retry_code)
                    if high_tools:
                        tool_names = [t[0] for t in high_tools]
                        tier_names = [t[1] for t in high_tools]
                        if not self._permission_gate.batch_confirm_tools(tool_names, tier_names):
                            logger.info("Script mode: user denied retry batch — falling back")
                            self._permission_gate.clear_pre_approved()
                            return None

                result = self._script_runner.execute(retry_code)
                result.retried = True

                # Clean up retry pre-approvals
                if self._permission_gate is not None:
                    self._permission_gate.clear_pre_approved()

        if not result.success:
            logger.info(
                "Script mode: failed after {} tool calls — falling back to planner. Error: {}",
                len(result.tool_calls), result.error[:200],
            )
            return None

        # Guard: if script "succeeded" but made 0 tool calls, it didn't do anything useful
        if len(result.tool_calls) == 0:
            logger.info("Script mode: 0 tool calls despite 'success' — falling back to Plan+Execute")
            return None

        # Success — stream the final answer
        logger.info(
            "Script mode: SUCCESS | {} tool calls | {:.1f}s | {} chars output",
            len(result.tool_calls), result.execution_time, len(result.output),
        )

        # Build final response from script output
        def stream_script_response() -> Generator[str, None, None]:
            """Use the LLM to compose a natural response from script output."""
            final_history = list(history)
            final_history.append({
                "role": "user",
                "content": (
                    f"I executed a script to handle your request. "
                    f"Here is the result:\n\n{result.output}\n\n"
                    f"Original request: {user_input}\n\n"
                    f"Now provide a clear, helpful response based on this data."
                ),
            })
            yield from self.brain.chat(final_history, mode="chat")

        return stream_script_response()

    # ------------------------------------------------------------------
    # Internal: ReAct loop
    # ------------------------------------------------------------------

    def _react_loop(
        self,
        user_input: str,
        history: list[dict],
    ) -> Generator[str, None, None]:
        """Run the Reason → Act → Observe loop for tool-using tasks (fallback).

        Used when the Planner is unavailable. Iterates up to
        MAX_REACT_ITERATIONS times. On each iteration:
          - Ask the LLM whether a tool is needed (or a final answer is ready).
          - If tool call: execute the tool, collect the observation.
          - If final answer: stream it and return.

        Args:
            user_input: The original user request.
            history:    Current message history (includes the user turn).

        Yields:
            Tokens from the final answer once the loop converges.
        """
        # Get tool schemas relevant to this intent
        tool_schemas = self._tools.get_schemas() if self._tools else []
        observations: list[str] = []

        working_history = list(history)

        for iteration in range(self.MAX_REACT_ITERATIONS):
            logger.debug("ReAct iteration {}/{}", iteration + 1, self.MAX_REACT_ITERATIONS)

            # Build the prompt for the tool-call decision
            if observations:
                obs_block = "\n\n".join(observations)
                tool_prompt = (
                    f"Original task: {user_input}\n\n"
                    f"Data already collected:\n{obs_block}\n\n"
                    "Do you need to call another tool to complete this task, "
                    "or do you have enough data to answer? "
                    "If you have enough data, respond with null."
                )
            else:
                tool_prompt = user_input

            # Ask for a tool call (or null if no tool needed)
            tool_call = self.brain.call_tool(tool_prompt, tool_schemas)

            if tool_call is None:
                # Model says no tool needed — stream the final answer
                logger.debug("ReAct: model chose to answer directly")
                if observations:
                    # Inject all observations into the history before the final answer
                    obs_summary = "\n\n".join(observations)
                    working_history.append({
                        "role": "user",
                        "content": (
                            f"Here is the data you collected:\n\n{obs_summary}\n\n"
                            f"Now answer the original question: {user_input}"
                        ),
                    })
                yield from self.brain.chat(working_history, mode="chat")
                return

            # Execute the tool
            tool_name = tool_call.get("tool", "")
            tool_args = tool_call.get("args", {})
            logger.debug("ReAct: calling tool '{}' with args: {}", tool_name, tool_args)

            try:
                result = self._tools.execute(tool_name, tool_args)
            except Exception as exc:  # noqa: BLE001
                result = f"Tool '{tool_name}' raised an error: {exc}"

            observation = self._format_observation(tool_name, result)
            observations.append(observation)

        # Exhausted iterations — ask for a best-effort answer with all observations
        logger.warning("ReAct loop hit max iterations ({}), forcing final answer", self.MAX_REACT_ITERATIONS)
        if observations:
            obs_summary = "\n\n".join(observations)
            working_history.append({
                "role": "user",
                "content": (
                    f"Here is the data you collected:\n\n{obs_summary}\n\n"
                    f"Now answer the original question: {user_input}"
                ),
            })
        yield from self.brain.chat(working_history, mode="chat")

    def _format_observation(self, tool_name: str, result: str) -> str:
        """Format a tool result into an observation message for the LLM.

        Args:
            tool_name: The name of the tool that was called.
            result:    The string output from the tool.

        Returns:
            A formatted observation string to inject into the message history.
        """
        return f"[Tool: {tool_name}]\nResult: {result}"
