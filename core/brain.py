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

import ast
import json
import re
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

        parsed = self._parse_tool_call_response(raw, tools)
        if parsed is not None:
            return parsed

        # Attempt JSON repair via a second LLM call
        repaired = self._repair_tool_json(raw, tools, preset)
        if repaired:
            parsed = self._parse_tool_call_response(repaired, tools)
            if parsed is not None:
                return parsed

        logger.warning("call_tool(): model did not return recoverable tool JSON: {!r}", raw[:200])
        return None

    def generate_script(
        self,
        task: str,
        tool_stubs: str,
        history: Optional[list[dict]] = None,
    ) -> Optional[str]:
        """Ask the LLM to generate a Python script that uses tool functions.

        Used by the programmatic tool calling system. Instead of producing
        a JSON plan, the LLM writes a Python script that calls tool
        functions directly, with loops, conditionals, and data processing.

        The script must:
          - Call tools as regular functions (not async).
          - Assign the final answer to a variable called `result`.
          - Use only allowed imports (json, re, math, datetime, collections).
          - NOT use open(), exec(), eval(), os, subprocess, requests.

        Args:
            task:       The user's request (reformulated by the Understander).
            tool_stubs: Typed function stubs for available tools (from
                        ToolProxyGenerator.get_tool_stubs()).
            history:    Optional recent conversation context.

        Returns:
            Python source code string, or None if the model didn't
            produce a valid script.

        Raises:
            OllamaNotRunningError: If Ollama is unreachable.
        """
        preset = self._get_preset("tools")

        script_prompt = (
            "You are a script generator. Write a Python script to accomplish the task.\n\n"
            "RULES:\n"
            "1. Tools are available as regular functions — call them directly\n"
            "2. Assign your final answer to a variable called `result`\n"
            "3. Keep the script simple and flat — no classes, no nested functions\n"
            "4. Use loops and conditionals freely for data processing\n"
            "5. Only import from: json, re, math, datetime, collections\n"
            "6. Do NOT use: open(), exec(), eval(), os, subprocess, requests\n"
            "7. Tool functions return strings — parse them as needed\n"
            "8. Output ONLY the Python code, no explanations, no markdown fences\n\n"
            f"AVAILABLE TOOL FUNCTIONS:\n{tool_stubs}\n\n"
            "EXAMPLE SCRIPT:\n"
            "# Task: Search for hackathons and save to file\n"
            'search_results = web_search(query="upcoming hackathons 2026", num_results=10)\n'
            "# Process results\n"
            'lines = search_results.split("\\n")\n'
            'relevant = [line for line in lines if "hackathon" in line.lower()]\n'
            'formatted = "\\n".join(relevant[:5])\n'
            "# Save to file\n"
            'write_file(path="hackathons.txt", content=formatted)\n'
            'result = f"Found {len(relevant)} hackathons, saved top 5 to hackathons.txt"\n\n'
            f"TASK: {task}\n\n"
            "Write the Python script now:"
        )

        # Add conversation context if available
        context_messages: list[dict] = []
        if history:
            # Include last 3 exchanges for context
            recent = history[-6:]
            for msg in recent:
                content = msg.get("content", "")
                if len(content) > 200:
                    content = content[:200] + "..."
                context_messages.append({"role": msg["role"], "content": content})

        context_messages.append({"role": "user", "content": script_prompt})

        messages = self._build_messages(context_messages, preset)

        kwargs: dict = dict(
            model=preset.name,
            messages=messages,
            stream=False,
            options={"temperature": self.config.script_mode.generation_temperature},
        )
        if self._supports_think(preset.name):
            kwargs["think"] = False  # Scripts don't need reasoning tokens

        logger.debug("generate_script() | task: {!r}", task[:80])

        try:
            response = self._client.chat(**kwargs)  # type: ignore[call-overload]
        except httpx.ConnectError as exc:
            raise OllamaNotRunningError(
                f"Lost connection to Ollama at {self.config.ollama_host}."
            ) from exc

        raw: str = (response.message.content or "").strip()
        logger.debug("generate_script() raw response: {} chars", len(raw))

        if not raw:
            return None

        # Strip markdown fences if present
        code = self._strip_script_fences(raw)

        if not code.strip():
            return None

        return code

    @staticmethod
    def _strip_script_fences(code: str) -> str:
        """Strip markdown code fences from generated script output.

        Handles ```python, ```py, and plain ``` fences.

        Args:
            code: Potentially fence-wrapped code string.

        Returns:
            Clean Python code without fences.
        """
        lines = code.strip().splitlines()
        if not lines:
            return ""

        # Strip leading fence
        if lines[0].strip().startswith("```"):
            lines = lines[1:]

        # Strip trailing fence
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]

        return "\n".join(lines)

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

    # ------------------------------------------------------------------
    # Tool-call response parsing helpers
    # ------------------------------------------------------------------

    def _parse_tool_call_response(self, raw: str, tools: list[dict]) -> Optional[dict]:
        """Parse a model tool-call response with multiple fallbacks.

        Supports:
        - Strict JSON object: {"tool": ..., "args": ...}
        - JSON inside markdown code fences
        - Embedded JSON object within surrounding text
        - Python-style calls like: web_search("...")
        """
        text = raw.strip()
        if not text or text.lower() == "null":
            return None

        # 1. Try direct JSON parse
        parsed = self._try_parse_tool_json(text)
        if parsed is not None:
            return parsed

        # 2. Strip markdown fences and retry
        if text.startswith("```"):
            lines = text.splitlines()
            unfenced = "\n".join(ln for ln in lines if not ln.startswith("```"))
            parsed = self._try_parse_tool_json(unfenced.strip())
            if parsed is not None:
                return parsed

        # 3. Extract embedded JSON object from surrounding text
        match = re.search(r"\{[\s\S]*\}", text)
        if match:
            parsed = self._try_parse_tool_json(match.group(0).strip())
            if parsed is not None:
                return parsed

        # 4. Parse Python-style function calls
        return self._parse_python_style_tool_call(text, tools)

    @staticmethod
    def _try_parse_tool_json(text: str) -> Optional[dict]:
        """Parse a strict JSON tool-call object."""
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            return None

        if not isinstance(payload, dict):
            return None
        if "tool" not in payload:
            return None
        if "args" not in payload or not isinstance(payload.get("args"), dict):
            payload["args"] = {}
        return payload

    def _repair_tool_json(self, raw: str, tools: list[dict], preset: "ModelConfig") -> Optional[str]:
        """Ask the model to convert malformed tool output into strict JSON."""
        try:
            repair_prompt = (
                "Convert the following assistant output into ONE valid JSON object for a tool call. "
                "Output only JSON in this exact shape: "
                '{"tool": "<tool_name>", "args": {<key>: <value>}}. '
                "If no tool call is intended, output null.\n\n"
                f"Available tools:\n{json.dumps(tools, indent=2)}\n\n"
                f"Assistant output to convert:\n{raw}"
            )
            messages = self._build_messages(
                [{"role": "user", "content": repair_prompt}],
                preset,
            )
            kwargs: dict = dict(
                model=preset.name,
                messages=messages,
                stream=False,
                options={"temperature": 0.0},
            )
            if self._supports_think(preset.name):
                kwargs["think"] = False

            repair_response = self._client.chat(**kwargs)  # type: ignore[call-overload]
            return (repair_response.message.content or "").strip()
        except Exception as exc:  # noqa: BLE001
            logger.warning("call_tool(): JSON repair attempt failed: {}", exc)
            return None

    @staticmethod
    def _parse_python_style_tool_call(text: str, tools: list[dict]) -> Optional[dict]:
        """Parse Python-like tool calls into {tool, args}.

        Example accepted forms:
            web_search("query")
            x = web_search("query")
            open_app(app_name="notepad")
        """
        tool_map = {t.get("name"): t for t in tools}
        if not tool_map:
            return None

        call_pattern = re.compile(r"(?P<name>[a-zA-Z_][a-zA-Z0-9_]*)\s*\((?P<args>[^\)]*)\)")

        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line and not line.startswith("{"):
                parts = line.split("=", 1)
                candidate = parts[1].strip()
            else:
                candidate = line

            match = call_pattern.search(candidate)
            if not match:
                continue

            tool_name = match.group("name")
            if tool_name not in tool_map:
                continue

            arg_src = match.group("args")
            try:
                expr = ast.parse(f"{tool_name}({arg_src})", mode="eval")
                call = expr.body
                if not isinstance(call, ast.Call):
                    continue
            except Exception:  # noqa: BLE001
                continue

            schema = tool_map[tool_name].get("parameters", {})
            properties = schema.get("properties", {})
            param_names = list(properties.keys())

            args: dict = {}
            for idx, node in enumerate(call.args):
                if idx >= len(param_names):
                    break
                try:
                    args[param_names[idx]] = ast.literal_eval(node)
                except Exception:  # noqa: BLE001
                    args[param_names[idx]] = ast.unparse(node) if hasattr(ast, "unparse") else str(node)

            for kw in call.keywords:
                if not kw.arg:
                    continue
                try:
                    args[kw.arg] = ast.literal_eval(kw.value)
                except Exception:  # noqa: BLE001
                    args[kw.arg] = ast.unparse(kw.value) if hasattr(ast, "unparse") else str(kw.value)

            return {"tool": tool_name, "args": args}

        return None
