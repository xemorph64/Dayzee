"""
tools/registry.py — Tool registration, discovery, and tier-gated execution.

Every tool in Dayzee is decorated with @tool, which registers it in the
global TOOL_REGISTRY at import time. The ToolRegistry provides:
  - Schema export (for feeding tools to the LLM).
  - Tier-gated execution (blocks HIGH/CRITICAL tools if not confirmed).
  - Centralised error handling with graceful string returns.

Security contract (see ADR-004):
  - Tool tiers are declared in code (this file) — never in prompts.
  - The ToolRegistry enforces tier gates BEFORE calling the tool function.
  - This file is immutable at runtime by design.

Usage:
    from tools.registry import tool, ToolRegistry
    from core.config import load_config

    cfg = load_config()
    registry = ToolRegistry(cfg)

    # List available tools as LLM-friendly schemas:
    schemas = registry.get_schemas()

    # Execute a tool (tier check happens here):
    result = registry.execute("read_file", {"path": "main.py"})
"""

from __future__ import annotations

import functools
import inspect
from enum import IntEnum
from typing import Any, Callable, Optional

from loguru import logger

from core.config import DayzeeConfig


# ---------------------------------------------------------------------------
# Permission tiers
# ---------------------------------------------------------------------------

class Tier(IntEnum):
    """Risk level tiers for tool actions.

    Lower numbers = more permissive. Higher numbers = require explicit user approval.

    Values:
        LOW:      Read-only, informational, reversible. No confirmation needed.
                  Examples: read_file, web_search, system_info.
        MEDIUM:   Creates/modifies files or spawns processes. Confirm before executing.
                  Examples: write_file, run_code.
        HIGH:     System-level or potentially destructive. Require PIN confirmation.
                  Examples: open_app, kill_process, network_requests.
        CRITICAL: Irreversible or modifies Dayzee itself. Require PIN + TOTP.
                  Examples: delete_file, self-modification, registry edits.
    """

    LOW = 0
    MEDIUM = 1
    HIGH = 2
    CRITICAL = 3


# ---------------------------------------------------------------------------
# Tool descriptor
# ---------------------------------------------------------------------------

class ToolDescriptor:
    """Metadata and callable for a registered tool.

    Attributes:
        name:        Unique tool identifier (snake_case).
        description: Plain-English description for the LLM.
        tier:        Permission Tier required to execute this tool.
        parameters:  JSON-Schema-style parameter specification.
        fn:          The underlying Python callable.
    """

    def __init__(
        self,
        name: str,
        description: str,
        tier: Tier,
        parameters: dict,
        fn: Callable,
    ) -> None:
        self.name = name
        self.description = description
        self.tier = tier
        self.parameters = parameters
        self.fn = fn

    def to_schema(self) -> dict:
        """Return the tool as an LLM-compatible schema dict.

        Returns:
            Dict with keys: name, description, parameters.
        """
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }


# ---------------------------------------------------------------------------
# Global registry storage
# ---------------------------------------------------------------------------

_REGISTRY: dict[str, ToolDescriptor] = {}


# ---------------------------------------------------------------------------
# @tool decorator
# ---------------------------------------------------------------------------

def tool(
    name: Optional[str] = None,
    *,
    description: str,
    tier: Tier = Tier.LOW,
    parameters: Optional[dict] = None,
) -> Callable:
    """Register a function as a Dayzee tool.

    Place this decorator on any callable that the agent loop should be
    able to invoke. The function is registered in the global _REGISTRY
    at import time.

    Args:
        name:        Override the tool name. Defaults to the function name.
        description: Human-readable description sent to the LLM.
        tier:        Permission tier for this tool (default: LOW).
        parameters:  JSON-Schema-format parameter dict. If omitted, a
                     minimal schema is inferred from the function signature.

    Returns:
        The original function, unmodified (decorator is transparent).

    Example:
        @tool(description="Read a file and return its contents.", tier=Tier.LOW)
        def read_file(path: str) -> str:
            ...
    """
    def decorator(fn: Callable) -> Callable:
        tool_name = name or fn.__name__
        schema = parameters or _infer_parameters(fn)
        descriptor = ToolDescriptor(
            name=tool_name,
            description=description,
            tier=tier,
            parameters=schema,
            fn=fn,
        )
        _REGISTRY[tool_name] = descriptor
        logger.debug(f"Registered tool '{tool_name}' (tier={tier.name})")

        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            return fn(*args, **kwargs)

        return wrapper

    return decorator


# ---------------------------------------------------------------------------
# ToolRegistry
# ---------------------------------------------------------------------------

class ToolRegistry:
    """Central executor for all registered tools.

    Handles tier enforcement, execution, and error normalisation.

    Attributes:
        config:     Root DayzeeConfig (for security thresholds).
        _registry:  Reference to the global tool descriptor dict.
    """

    def __init__(self, config: DayzeeConfig) -> None:
        """Initialise the ToolRegistry.

        Args:
            config: Loaded DayzeeConfig. Used to look up
                    security.require_confirm_above.
        """
        self.config = config
        self._registry = _REGISTRY
        self._permission_gate = None  # Optional PermissionGate, set via set_permission_gate()

    def set_permission_gate(self, gate) -> None:
        """Attach a PermissionGate for tier-based access control.

        Args:
            gate: A PermissionGate instance from security/permissions.py.
        """
        self._permission_gate = gate

    def get_schemas(self, tier_limit: Tier = Tier.HIGH) -> list[dict]:
        """Return tool schemas for all tools up to (and including) tier_limit.

        Args:
            tier_limit: Only include tools with tier <= this value.
                        Defaults to HIGH (excludes CRITICAL tools from LLM view).

        Returns:
            List of tool schema dicts, suitable for passing to the LLM.
        """
        return [
            desc.to_schema()
            for desc in self._registry.values()
            if desc.tier <= tier_limit
        ]

    def execute(self, tool_name: str, args: dict) -> str:
        """Execute a tool by name after checking the tier gate.

        If a PermissionGate is attached, it is checked before execution.
        If no gate is attached, all tools execute immediately (Phase 1
        behaviour).

        Args:
            tool_name: The registered name of the tool to call.
            args:      Keyword arguments to pass to the tool function.

        Returns:
            String result of the tool execution, or a descriptive error
            string if the tool failed, was not found, or was blocked by tier.
        """
        if tool_name not in self._registry:
            return f"Error: tool '{tool_name}' not found. Available: {self.list_tools()}"

        descriptor = self._registry[tool_name]

        # Tier gate check (if PermissionGate is wired up)
        if self._permission_gate is not None:
            allowed = self._permission_gate.check(tool_name, descriptor.tier, args or {})
            if not allowed:
                return f"Permission denied: tool '{tool_name}' (tier {descriptor.tier.name}) was blocked."

        try:
            result = descriptor.fn(**(args or {}))
            return str(result)
        except TypeError as exc:
            return f"Error: bad arguments for tool '{tool_name}': {exc}"
        except Exception as exc:  # noqa: BLE001
            return f"Error running tool '{tool_name}': {exc}"

    def list_tools(self) -> list[str]:
        """Return the names of all registered tools.

        Returns:
            Sorted list of tool name strings.
        """
        return sorted(self._registry.keys())

    def get_tool_stubs(self, tier_limit: Tier = Tier.HIGH) -> str:
        """Return typed Python function stubs for tools, for LLM prompts.

        Generates function signatures with type hints and docstrings
        so the LLM knows exactly what each tool accepts and returns
        when writing programmatic scripts.

        Args:
            tier_limit: Only include tools with tier <= this value.

        Returns:
            Multi-line string of function stub definitions.
        """
        from core.tool_proxy import ToolProxyGenerator

        proxy_gen = ToolProxyGenerator(self, max_tier=tier_limit)
        return proxy_gen.get_tool_stubs()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _infer_parameters(fn: Callable) -> dict:
    """Infer a basic JSON-schema parameter dict from function annotations.

    Maps Python type hints to JSON Schema types. Falls back to 'string'
    for any type that cannot be mapped.

    Args:
        fn: The function to inspect.

    Returns:
        A dict with 'type', 'properties', and 'required' keys.
    """
    type_map = {str: "string", int: "integer", float: "number", bool: "boolean"}
    sig = inspect.signature(fn)
    properties = {}
    required = []

    for param_name, param in sig.parameters.items():
        if param_name == "self":
            continue
        annotation = param.annotation
        json_type = type_map.get(annotation, "string")
        properties[param_name] = {"type": json_type}
        if param.default is inspect.Parameter.empty:
            required.append(param_name)

    return {
        "type": "object",
        "properties": properties,
        "required": required,
    }
