"""
core/config.py — Central configuration for Dayzee.

All tuneable values live here. No magic numbers elsewhere in the codebase.
Configuration loads from 'dayzee.yaml' if present; falls back to safe defaults.

Usage:
    from core.config import load_config
    cfg = load_config()
    print(cfg.model.chat.name)        # "qwen3:8b"
    print(cfg.paths.data_dir)         # Path("data")
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

import yaml


# ---------------------------------------------------------------------------
# Model configuration
# ---------------------------------------------------------------------------

@dataclass
class ModelConfig:
    """Configuration for a single LLM role/preset.

    Attributes:
        name:           Ollama model tag, e.g. "qwen3:8b".
        temperature:    Sampling temperature (0.0 = deterministic, 1.0 = creative).
        context_length: Maximum context window in tokens fed to the model.
        system_prompt:  Role-specific system message prepended to every conversation.
        think:          Whether to inject the '/think' token for Qwen3 thinking mode.
    """

    name: str
    temperature: float
    context_length: int
    system_prompt: str
    think: bool = False


def _reason_config() -> ModelConfig:
    """Return the default ModelConfig for deep reasoning tasks.

    Uses qwen3:14b for deeper reasoning when available. The 14B model
    runs in hybrid mode (partial GPU + CPU offload) on 6GB VRAM hardware
    and is loaded on demand, not always resident. Falls back to qwen3:8b
    via dayzee.yaml override if the 14B model is not pulled.
    """
    return ModelConfig(
        name="qwen3:14b",
        temperature=0.3,
        context_length=8192,
        system_prompt=(
            "You are a careful, logical reasoning assistant. "
            "Think step-by-step before giving your final answer. "
            "Show your reasoning. Be precise and thorough."
        ),
        think=True,
    )


def _code_config() -> ModelConfig:
    """Return the default ModelConfig for code generation and debugging."""
    return ModelConfig(
        name="qwen2.5-coder:7b",
        temperature=0.2,
        context_length=8192,
        system_prompt=(
            "You are an expert Python developer. "
            "Write clean, idiomatic code with type hints and docstrings. "
            "Prefer simple, readable solutions over clever ones. "
            "Never include explanations unless asked — output code only."
        ),
    )


def _chat_config() -> ModelConfig:
    """Return the default ModelConfig for casual conversational responses."""
    return ModelConfig(
        name="qwen3:8b",
        temperature=0.7,
        context_length=4096,
        system_prompt=(
            "You are Dayzee, a helpful personal AI assistant running locally on this machine. "
            "Be concise and friendly. Speak naturally. "
            "You have access to tools — use them when answering requires real information."
        ),
    )


def _tools_config() -> ModelConfig:
    """Return the default ModelConfig for structured tool-call requests."""
    return ModelConfig(
        name="qwen3:8b",
        temperature=0.1,
        context_length=4096,
        system_prompt=(
            "You are a precise function-calling assistant. "
            "When given a task, respond ONLY with a valid JSON object in the form: "
            '{"tool": "<tool_name>", "args": {<key>: <value>}}. '
            "Do not include any other text. If no tool is needed, respond with null."
        ),
    )


@dataclass
class ModelPresets:
    """Collection of all LLM role presets used by Dayzee.

    Attributes:
        reason: Preset for deep thinking / chain-of-thought tasks.
        code:   Preset for code generation and debugging.
        chat:   Preset for casual conversational responses.
        tools:  Preset for structured tool-call JSON generation.
    """

    reason: ModelConfig = field(default_factory=_reason_config)
    code: ModelConfig = field(default_factory=_code_config)
    chat: ModelConfig = field(default_factory=_chat_config)
    tools: ModelConfig = field(default_factory=_tools_config)


# ---------------------------------------------------------------------------
# Path configuration
# ---------------------------------------------------------------------------

@dataclass
class PathConfig:
    """File system paths used across Dayzee.

    All paths are relative to the project root by default.
    Instantiate with absolute paths where needed.

    Attributes:
        data_dir:       Root directory for all runtime data (logs, DB).
        logs_dir:       Directory for structured log files.
        db_path:        SQLite file for episodic memory / conversation history.
        prompts_dir:    Directory for YAML prompt templates (optional).
        config_file:    Path to the user's dayzee.yaml config override file.
    """

    data_dir: Path = field(default_factory=lambda: Path("data"))
    logs_dir: Path = field(default_factory=lambda: Path("data/logs"))
    db_path: Path = field(default_factory=lambda: Path("data/db/dayzee.sqlite"))
    prompts_dir: Path = field(default_factory=lambda: Path("prompts"))
    config_file: Path = field(default_factory=lambda: Path("dayzee.yaml"))

    def ensure_dirs(self) -> None:
        """Create all required directories if they do not already exist."""
        for path in (self.data_dir, self.logs_dir, self.db_path.parent, self.prompts_dir):
            path.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Security configuration
# ---------------------------------------------------------------------------

@dataclass
class ScriptModeConfig:
    """Configuration for V3 programmatic tool calling (script mode).

    Script mode lets the LLM generate Python scripts that call tool
    functions directly instead of producing JSON plans. These settings
    control safety limits, execution policy, and the kill switch.

    Attributes:
        enabled:                Global on/off toggle for script mode.
        timeout:                Max seconds before a script is killed.
        max_retries:            Max retry attempts on script failure.
        max_script_lines:       Maximum allowed lines in a generated script.
        min_tool_threshold:     Minimum matched tools before script mode activates.
        max_tier:               Maximum tool tier allowed in scripts (int value of Tier enum).
                                0 = LOW, 1 = MEDIUM, 2 = HIGH. CRITICAL (3) is never allowed.
        excluded_tools:         Tool names to exclude from script mode entirely.
        generation_temperature: LLM temperature for script generation.
    """

    enabled: bool = True
    timeout: float = 60.0
    max_retries: int = 1
    max_script_lines: int = 200
    min_tool_threshold: int = 3
    max_tier: int = 2  # Tier.HIGH
    excluded_tools: list[str] = field(default_factory=list)
    generation_temperature: float = 0.2


# ---------------------------------------------------------------------------
# Security configuration
# ---------------------------------------------------------------------------

@dataclass
class SecurityConfig:
    """Security and permission settings.

    Attributes:
        require_confirm_above: Tool tier at or above which the user must confirm.
            0 = never confirm, 1 = confirm MEDIUM+, 2 = confirm HIGH+, 3 = confirm CRITICAL only.
            Default: 1 (confirm anything MEDIUM and above).
        audit_log_path:   Path to the append-only audit log file.
        totp_secret_key:  Environment variable name holding the TOTP secret (never stored in config).
    """

    require_confirm_above: int = 1
    audit_log_path: Path = field(default_factory=lambda: Path("data/logs/audit.jsonl"))
    totp_secret_env_var: str = "DAYZEE_TOTP_SECRET"


# ---------------------------------------------------------------------------
# Top-level config
# ---------------------------------------------------------------------------

@dataclass
class DayzeeConfig:
    """Root configuration object for Dayzee.

    Combining all sub-configs into one object makes passing config around
    the codebase simple: every component accepts a DayzeeConfig.

    Attributes:
        model:       LLM role presets.
        paths:       File system paths.
        security:    Permission and audit settings.
        script_mode: V3 programmatic tool calling settings.
        ollama_host: Base URL for the Ollama API server.
        debug:       Enable verbose debug logging when True.
    """

    model: ModelPresets = field(default_factory=ModelPresets)
    paths: PathConfig = field(default_factory=PathConfig)
    security: SecurityConfig = field(default_factory=SecurityConfig)
    script_mode: ScriptModeConfig = field(default_factory=ScriptModeConfig)
    ollama_host: str = "http://localhost:11434"
    debug: bool = False


# ---------------------------------------------------------------------------
# Loaders
# ---------------------------------------------------------------------------

def load_config(config_path: Optional[Path] = None) -> DayzeeConfig:
    """Load Dayzee configuration from a YAML file, with soft defaults.

    If the config file does not exist, returns a DayzeeConfig with all
    default values — Dayzee will still work with zero configuration.

    Args:
        config_path: Path to the YAML config file.
            Defaults to 'dayzee.yaml' in the current working directory.

    Returns:
        A fully populated DayzeeConfig instance.

    Example:
        cfg = load_config()
        cfg = load_config(Path("/home/user/.dayzee/config.yaml"))
    """
    cfg = DayzeeConfig()

    path = config_path or Path("dayzee.yaml")
    if not path.exists():
        return cfg

    with path.open("r", encoding="utf-8") as f:
        data: dict = yaml.safe_load(f) or {}

    # Shallow override for known top-level keys
    if "ollama_host" in data:
        cfg.ollama_host = data["ollama_host"]
    if "debug" in data:
        cfg.debug = bool(data["debug"])

    # Override individual model presets
    if "model" in data:
        for role in ("reason", "code", "chat", "tools"):
            if role in data["model"]:
                current: ModelConfig = getattr(cfg.model, role)
                for k, v in data["model"][role].items():
                    if hasattr(current, k):
                        setattr(current, k, v)

    # Override path config
    if "paths" in data:
        for k, v in data["paths"].items():
            if hasattr(cfg.paths, k):
                setattr(cfg.paths, k, Path(v))

    # Override security config
    if "security" in data:
        for k, v in data["security"].items():
            if hasattr(cfg.security, k):
                val = Path(v) if k == "audit_log_path" else v
                setattr(cfg.security, k, val)

    # Override script_mode config
    if "script_mode" in data:
        for k, v in data["script_mode"].items():
            if hasattr(cfg.script_mode, k):
                # excluded_tools can come in as YAML list — store as-is
                setattr(cfg.script_mode, k, v)

    return cfg


def save_config(cfg: DayzeeConfig, config_path: Optional[Path] = None) -> None:
    """Serialize a DayzeeConfig to a YAML file.

    Only writes values that differ from the defaults, keeping the config
    file minimal and readable.

    Args:
        cfg:         The DayzeeConfig instance to serialize.
        config_path: Where to write the file. Defaults to 'dayzee.yaml'.
    """
    path = config_path or Path("dayzee.yaml")

    # Convert dataclasses to plain dict; convert Path objects to strings
    def _serialise(obj: object) -> object:
        if isinstance(obj, Path):
            return str(obj)
        if hasattr(obj, "__dataclass_fields__"):
            return {k: _serialise(v) for k, v in asdict(obj).items()}  # type: ignore[arg-type]
        return obj

    data = _serialise(cfg)

    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, default_flow_style=False, allow_unicode=True)
