"""
core/orchestrator.py — Intent classification, routing, and the agent loop.

The Orchestrator is Dayzee's 'manager'. It:
  1. Classifies what the user wants (intent detection).
  2. Decides which specialist mode or tool to use.
  3. Runs the ReAct loop: Reason → Tool Call → Observe → Reason → …
  4. Returns a final answer.

Phase 1 implementation: custom Python (no LangGraph).
LangGraph migration is scheduled for Phase 3 when interrupt() gates and
state persistence are needed. See ADR-008.

Usage:
    from core.config import load_config
    from core.brain import Brain
    from core.orchestrator import Orchestrator

    cfg = load_config()
    brain = Brain(cfg)
    orch = Orchestrator(cfg, brain)

    for token in orch.run("read main.py and explain it"):
        print(token, end="", flush=True)
"""

from __future__ import annotations

from enum import Enum
from typing import Generator

from loguru import logger

from core.brain import Brain
from core.config import DayzeeConfig


# ---------------------------------------------------------------------------
# Intent categories
# ---------------------------------------------------------------------------

class Intent(str, Enum):
    """High-level categories of user requests.

    Used by the Orchestrator to decide which mode or specialist to invoke.

    Values:
        CHAT:        Casual conversation, quick Q&A, no tools needed.
        REASON:      Complex multi-step reasoning, brainstorming.
        CODE:        Write, debug, or review code.
        FILE:        Read, write, or search files on disk.
        SYSTEM:      Query or control the operating system (RAM, CPU, processes).
        WEB:         Fetch or search information from the internet.
        RUN_CODE:    Execute a code snippet in a sandboxed subprocess.
        APP_CONTROL: Open, close, or interact with a Windows application.
        UNKNOWN:     Intent could not be determined; fall back to CHAT.
    """

    CHAT = "chat"
    REASON = "reason"
    CODE = "code"
    FILE = "file"
    SYSTEM = "system"
    WEB = "web"
    RUN_CODE = "run_code"
    APP_CONTROL = "app_control"
    UNKNOWN = "unknown"


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

class Orchestrator:
    """Manage the full lifecycle of a user request.

    Attributes:
        config:   Root DayzeeConfig.
        brain:    Brain instance for LLM calls.
        _tools:   Registered tool executor (set via set_tools).
        _memory:  Conversation memory instance (set via set_memory).
    """

    MAX_REACT_ITERATIONS = 6  # Hard cap on Reason→Act cycles per request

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

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def run(self, user_input: str) -> Generator[str, None, None]:
        """Process a user message and stream the response.

        Workflow:
          1. Retrieve relevant memory context.
          2. Classify intent.
          3. Dispatch to the appropriate handler (chat / tool loop / etc.).
          4. Stream tokens to the caller.
          5. Persist the exchange to memory.

        Args:
            user_input: Raw text from the user.

        Yields:
            String tokens forming the assistant's response.
        """
        raise NotImplementedError

    def classify_intent(self, user_input: str) -> Intent:
        """Classify the user's intent using a fast heuristic + LLM pass.

        Phase 1 implementation: keyword heuristics first (fast, no LLM call),
        then fall back to an LLM classification call for ambiguous inputs.

        Args:
            user_input: The raw user message.

        Returns:
            An Intent enum value.
        """
        raise NotImplementedError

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

    # ------------------------------------------------------------------
    # Internal: ReAct loop
    # ------------------------------------------------------------------

    def _react_loop(
        self,
        user_input: str,
        intent: Intent,
    ) -> Generator[str, None, None]:
        """Run the Reason → Act → Observe loop for tool-using tasks.

        Iterates up to MAX_REACT_ITERATIONS times. On each iteration:
          - Ask the LLM whether a tool is needed (or a final answer is ready).
          - If tool call: execute the tool, collect the observation.
          - If final answer: stream it and return.

        Args:
            user_input: The original user request.
            intent:     Classified intent (determines which tool subset to offer).

        Yields:
            Tokens from the final answer once the loop converges.
        """
        raise NotImplementedError

    def _format_observation(self, tool_name: str, result: str) -> str:
        """Format a tool result into an observation message for the LLM.

        Args:
            tool_name: The name of the tool that was called.
            result:    The string output from the tool.

        Returns:
            A formatted observation string to inject into the message history.
        """
        return f"[Tool: {tool_name}]\nResult: {result}"
