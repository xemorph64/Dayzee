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

import httpx
import ollama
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
        preset = self._get_preset(mode)
        full_messages = self._build_messages(messages, preset)

        kwargs: dict = dict(
            model=preset.name,
            messages=full_messages,
            stream=True,
            options={"temperature": preset.temperature},
        )
        if self._supports_think(preset.name):
            kwargs["think"] = preset.think

        logger.debug(
            "chat() | mode={} model={} think={} messages={}",
            mode, preset.name, preset.think, len(full_messages),
        )

        try:
            for chunk in self._client.chat(**kwargs):  # type: ignore[call-overload]
                token: str = chunk.message.content or ""
                if token:
                    yield token
        except ollama.ResponseError as exc:
            if "not found" in str(exc).lower():
                raise ModelNotFoundError(
                    f"Model '{preset.name}' is not available in Ollama. "
                    f"Run: ollama pull {preset.name}"
                ) from exc
            raise
        except httpx.ConnectError as exc:
            raise OllamaNotRunningError(
                f"Lost connection to Ollama at {self.config.ollama_host}."
            ) from exc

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
        yield from self.chat([{"role": "user", "content": prompt}], mode="reason")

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
        preset = self._get_preset("tools")

        tool_list_text = json.dumps(tools, indent=2)
        user_content = (
            f"Available tools:\n{tool_list_text}\n\n"
            f"Task: {prompt}"
        )
        messages = self._build_messages(
            [{"role": "user", "content": user_content}],
            preset,
        )

        kwargs: dict = dict(
            model=preset.name,
            messages=messages,
            stream=False,
            options={"temperature": preset.temperature},
        )
        if self._supports_think(preset.name):
            kwargs["think"] = False  # tool calls never need thinking

        logger.debug("call_tool() | model={} tools={}", preset.name, len(tools))

        try:
            response = self._client.chat(**kwargs)  # type: ignore[call-overload]
        except httpx.ConnectError as exc:
            raise OllamaNotRunningError(
                f"Lost connection to Ollama at {self.config.ollama_host}."
            ) from exc

        raw: str = (response.message.content or "").strip()
        logger.debug("call_tool() raw response: {!r}", raw[:200])

        if not raw or raw.lower() == "null":
            return None

        # Strip markdown code fences if the model wraps JSON in them
        if raw.startswith("```"):
            lines = raw.splitlines()
            raw = "\n".join(
                ln for ln in lines if not ln.startswith("```")
            ).strip()

        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("call_tool(): model did not return valid JSON: {!r}", raw[:200])
            return None

        if not isinstance(parsed, dict) or "tool" not in parsed:
            logger.warning("call_tool(): unexpected JSON shape: {!r}", parsed)
            return None

        return parsed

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
        result = list(messages)

        # Always keep system message; find safe starting index for trimming
        trim_start = 1 if result and result[0].get("role") == "system" else 0

        while len(result) > trim_start:
            total = sum(self.count_tokens(m.get("content", "")) for m in result)
            if total <= max_tokens:
                break
            # Remove the oldest non-system message
            result.pop(trim_start)

        return result

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get_preset(self, mode: str) -> ModelConfig:
        """Return the ModelConfig for the given mode string.

        If the configured model is not available in Ollama, falls back
        to the primary chat model (qwen3:8b) with the same settings.

        Args:
            mode: One of "chat", "reason", "code", "tools".

        Returns:
            The corresponding ModelConfig preset.

        Raises:
            ValueError: If mode is not recognised.
        """
        presets = {
            "chat": self.config.model.chat,
            "reason": self.config.model.reason,
            "code": self.config.model.code,
            "tools": self.config.model.tools,
        }
        if mode not in presets:
            raise ValueError(
                f"Unknown mode '{mode}'. Choose from: {list(presets.keys())}"
            )
        preset = presets[mode]

        # Graceful fallback: if the configured model isn't pulled, use chat model
        if preset.name != self.config.model.chat.name:
            try:
                self._client.show(preset.name)
            except Exception:  # noqa: BLE001
                logger.warning(
                    "Model '{}' not available for mode '{}', falling back to '{}'",
                    preset.name, mode, self.config.model.chat.name,
                )
                # Return a copy with the chat model name but keep other preset settings
                return ModelConfig(
                    name=self.config.model.chat.name,
                    temperature=preset.temperature,
                    context_length=preset.context_length,
                    system_prompt=preset.system_prompt,
                    think=preset.think,
                )
        return preset

    def _connect(self) -> ollama.Client:
        """Initialise and return an Ollama client, verifying reachability.

        Returns:
            An ollama.Client instance connected to config.ollama_host.

        Raises:
            OllamaNotRunningError: If the server cannot be reached.
        """
        client = ollama.Client(host=self.config.ollama_host)
        try:
            client.list()  # lightweight ping — raises if Ollama is not running
            logger.debug("Ollama reachable at {}", self.config.ollama_host)
        except httpx.ConnectError as exc:
            raise OllamaNotRunningError(
                f"Cannot reach Ollama at {self.config.ollama_host}. "
                "Make sure 'ollama serve' is running."
            ) from exc
        return client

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
        if messages and messages[0].get("role") == "system":
            return list(messages)  # already has a system message
        return [{"role": "system", "content": preset.system_prompt}] + list(messages)

    def _inject_think_token(self, messages: list[dict], think: bool) -> list[dict]:
        """Inject Qwen3 thinking-mode control token into the last user message.

        NOTE: In practice we pass the 'think' kwarg directly to ollama.Client.chat()
        which is more reliable than text-token injection. This method exists as a
        fallback for clients that do not support the kwarg.

        Args:
            messages: Message list. Modified copy is returned.
            think:    True → prepend '/think', False → prepend '/nothink'.

        Returns:
            Modified message list with the token injected.
        """
        token = "/think" if think else "/nothink"
        result = list(messages)
        # Find first user message and prepend the token
        for i, msg in enumerate(result):
            if msg.get("role") == "user":
                result[i] = {
                    **msg,
                    "content": f"{token}\n{msg['content']}",
                }
                break
        return result

    @staticmethod
    def _supports_think(model_name: str) -> bool:
        """Return True if the model supports the 'think' kwarg.

        Only Qwen3 family models support this parameter. Passing it to other
        models (e.g. qwen2.5-coder) results in an HTTP 400 from Ollama.
        """
        return "qwen3" in model_name.lower()
