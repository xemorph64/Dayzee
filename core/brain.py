"""
core/brain.py — LLM interface layer wrapping Ollama.

Brain is the single point of contact between Dayzee's logic and the local
language models. All LLM calls — chat, reasoning, tool-call parsing — go
through this class.

Key design choices:
  - Streaming-first: every method yields tokens as they arrive.
  - Mode-switching: 'think' vs 'nothink' tokens control Qwen3's reasoning
    mode without loading a second model in Phase 1.
  - Error isolation: Ollama errors (not running, model missing, timeout)
    raise specific exception types so callers can handle them gracefully.

Usage:
    from core.config import load_config
    from core.brain import Brain

    cfg = load_config()
    brain = Brain(cfg)

    for token in brain.chat([{"role": "user", "content": "Hello!"}]):
        print(token, end="", flush=True)
"""

from __future__ import annotations

import json
import time
from typing import Generator, Optional

from loguru import logger

from core.config import DayzeeConfig, ModelConfig


# ---------------------------------------------------------------------------
# Custom exceptions
# ---------------------------------------------------------------------------

class OllamaNotRunningError(RuntimeError):
    """Raised when Ollama is not reachable at the configured host.

    Fix:
        Run 'ollama serve' in a terminal, or install Ollama from https://ollama.com
    """


class ModelNotFoundError(RuntimeError):
    """Raised when the requested model is not available in Ollama.

    Fix:
        Run 'ollama pull <model_name>' to download the model.
    """


# ---------------------------------------------------------------------------
# Brain
# ---------------------------------------------------------------------------

class Brain:
    """Ollama LLM interface for Dayzee.

    Wraps the Ollama Python client with Dayzee-specific behaviour:
    streaming, thinking-mode toggling, tool-call parsing, and error
    handling with helpful messages.

    Attributes:
        config:  Root Dayzee configuration.
        _client: Ollama Python client instance (lazy-initialised).
    """

    def __init__(self, config: DayzeeConfig) -> None:
        """Initialise Brain and verify the Ollama server is reachable.

        Args:
            config: Loaded DayzeeConfig. Brain reads model names and the
                    Ollama host URL from this object.

        Raises:
            OllamaNotRunningError: If Ollama cannot be contacted.
        """
        self.config = config
        self._client = self._connect()

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def chat(
        self,
        messages: list[dict],
        mode: str = "chat",
    ) -> Generator[str, None, None]:
        """Stream a chat response token-by-token from Ollama.

        Args:
            messages: OpenAI-format message list,
                e.g. [{"role": "user", "content": "Hello"}, ...].
                A system message will be prepended from the preset if
                the list does not already start with one.
            mode:     Which ModelConfig preset to use.
                      One of: "chat", "reason", "code", "tools".
                      Defaults to "chat".

        Yields:
            Individual string tokens as they stream from the model.

        Raises:
            OllamaNotRunningError: If Ollama goes away mid-stream.
            ModelNotFoundError:    If the configured model is not pulled.
        """
        raise NotImplementedError

    def think(self, prompt: str) -> Generator[str, None, None]:
        """Stream a deep-reasoning response using the 'reason' preset.

        Convenience wrapper around chat() that formats the prompt as a
        single user message and applies the REASON ModelConfig (which
        enables Qwen3 thinking mode via the /think token).

        Args:
            prompt: The question or task that requires careful reasoning.

        Yields:
            Individual string tokens from the model.
        """
        raise NotImplementedError

    def call_tool(
        self,
        prompt: str,
        tools: list[dict],
    ) -> Optional[dict]:
        """Generate a structured tool-call JSON from the model.

        Sends the prompt alongside a list of available tool schemas.
        Parses the model's response as JSON and returns the tool-call
        dict, or None if the model decides no tool is needed.

        Args:
            prompt: The user's request, as a plain string.
            tools:  List of tool descriptor dicts, each with at minimum
                    {"name": str, "description": str, "parameters": dict}.

        Returns:
            {"tool": "<tool_name>", "args": {<key>: <value>}} on success.
            None if the model returns null or the response cannot be parsed.

        Raises:
            OllamaNotRunningError: If Ollama is unreachable.
        """
        raise NotImplementedError

    def count_tokens(self, text: str) -> int:
        """Estimate the token count for a string.

        Uses a rough heuristic (words × 1.3) rather than a real tokeniser.
        Accurate enough for context-window management without adding a
        dependency on a tokeniser library in Phase 1.

        Args:
            text: Any string to estimate the token count for.

        Returns:
            Estimated token count as an integer.
        """
        return int(len(text.split()) * 1.3)

    def trim_history(
        self,
        messages: list[dict],
        max_tokens: int,
    ) -> list[dict]:
        """Trim message history to fit within a token budget.

        Removes the oldest non-system messages until the total estimated
        token count falls below max_tokens. The system message (if present
        at index 0) is always preserved.

        Args:
            messages:   Full message history (OpenAI format).
            max_tokens: Token budget. Messages are dropped until the total
                        is at or below this value.

        Returns:
            A new list of messages that fits within the budget.
        """
        raise NotImplementedError

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _connect(self):
        """Initialise and return an Ollama client, verifying reachability.

        Returns:
            An ollama.Client instance connected to config.ollama_host.

        Raises:
            OllamaNotRunningError: If the server cannot be reached.
        """
        raise NotImplementedError

    def _build_messages(
        self,
        messages: list[dict],
        preset: ModelConfig,
    ) -> list[dict]:
        """Prepend the preset system prompt if messages lack a system message.

        Args:
            messages: Existing message list.
            preset:   ModelConfig whose system_prompt should be injected.

        Returns:
            A new message list with a system message at index 0.
        """
        raise NotImplementedError

    def _inject_think_token(self, messages: list[dict], think: bool) -> list[dict]:
        """Inject Qwen3 thinking-mode control token into the last user message.

        Qwen3 models respond to '/think' (enable chain-of-thought) and
        '/nothink' (skip it) tokens at the start of the first user message.

        Args:
            messages: Message list. Modified copy is returned.
            think:    True → prepend '/think', False → prepend '/nothink'.

        Returns:
            Modified message list with the token injected.
        """
        raise NotImplementedError
