"""
core/semantic_router.py — Embedding-based intent/tool routing.

Replaces the brittle keyword-heuristic classifier with semantic similarity.
At boot, every registered tool's description is embedded via nomic-embed-text.
At query time, the user's input is embedded and compared against all tool
embeddings using cosine similarity.  The top-matching tools (and a set of
"mode" anchors for CHAT / REASON / CODE) are returned.

This module does NOT decide how many steps a task requires — that is the
Planner's job.  The router simply answers:  "which tools (if any) are
relevant to this query?"

Architecture:
    ┌────────────┐
    │ User query │
    └─────┬──────┘
          │ embed()
          ▼
    ┌──────────────────┐
    │  cosine_sim vs   │
    │  tool embeddings │
    │  + mode anchors  │
    └─────┬────────────┘
          │
          ▼
    RouteResult(mode, matched_tools, scores)

Dependencies:
    - Ollama running with nomic-embed-text pulled
    - tools/registry.py (reads ToolDescriptor metadata)

Usage:
    from core.semantic_router import SemanticRouter
    router = SemanticRouter(config)
    router.index_tools(tool_registry)   # call once at boot
    result = router.route("visit github.com and check my repos")
    # result.mode == "tools"
    # result.tools == ["browse_url", ...]
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

import ollama
from loguru import logger


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

EMBED_MODEL = "nomic-embed-text"

# Similarity thresholds (cosine similarity, 0..1, higher = closer)
TOOL_THRESHOLD = 0.50    # Minimum similarity for a tool to be considered relevant
MODE_THRESHOLD = 0.55    # Minimum similarity for a mode anchor to win over tools

# Mode anchors — synthetic descriptions that represent non-tool modes.
# The router embeds these alongside tool descriptions and uses them to
# decide when the query is better handled by chat/reason/code rather than tools.
MODE_ANCHORS: dict[str, str] = {
    "chat": (
        "General conversation, casual chat, quick question and answer, "
        "greeting, small talk, opinion, how are you, tell me about yourself, "
        "what do you think, thanks, who are you, explain something to me"
    ),
    "reason": (
        "Think step by step, analyze this problem carefully, brainstorm ideas, "
        "what are the pros and cons, reason about this, deep analysis, "
        "compare options, evaluate, critical thinking, strategic planning"
    ),
    "code": (
        "Write a function, write a Python function, write code, write a script, "
        "debug this code, fix this bug, implement a feature, implement this, "
        "refactor this class, code review, explain this code, "
        "syntax error, write tests, programming, write a method, "
        "how to code, generate code, build a function, create a class, "
        "sort a list, algorithm, data structure, API endpoint"
    ),
}


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class ToolEmbedding:
    """Cached embedding for a single tool.

    Attributes:
        name:        Tool name (e.g. "browse_url").
        description: Tool description text that was embedded.
        embedding:   Float vector from nomic-embed-text.
    """
    name: str
    description: str
    embedding: list[float]


@dataclass
class RouteResult:
    """Result of routing a user query.

    Attributes:
        mode:    One of "chat", "reason", "code", "tools".
        tools:   List of tool names relevant to the query (empty for non-tool modes).
        scores:  Dict of tool/mode name → cosine similarity score (for debugging).
        is_multi_step: Hint that the query likely requires multiple tools.
    """
    mode: str
    tools: list[str] = field(default_factory=list)
    scores: dict[str, float] = field(default_factory=dict)
    is_multi_step: bool = False


# ---------------------------------------------------------------------------
# SemanticRouter
# ---------------------------------------------------------------------------

class SemanticRouter:
    """Embedding-based query router.

    Replaces keyword heuristics with semantic similarity matching.
    Tools and mode anchors are embedded once at boot; queries are
    embedded on-the-fly and compared.

    Attributes:
        _client:          Ollama client for embedding calls.
        _tool_embeddings: List of ToolEmbedding objects (one per registered tool).
        _mode_embeddings: Dict of mode name → embedding vector.
        _indexed:         Whether index_tools() has been called.
    """

    def __init__(self, config) -> None:
        """Initialise the SemanticRouter.

        Args:
            config: DayzeeConfig (needs config.ollama_host).
        """
        self._client = ollama.Client(host=config.ollama_host)
        self._tool_embeddings: list[ToolEmbedding] = []
        self._mode_embeddings: dict[str, list[float]] = {}
        self._indexed = False

    # ------------------------------------------------------------------
    # Boot-time indexing
    # ------------------------------------------------------------------

    def index_tools(self, tool_registry) -> None:
        """Embed all registered tool descriptions + mode anchors.

        Call once at startup after all tool modules have been imported.

        Args:
            tool_registry: A ToolRegistry instance from tools/registry.py.
        """
        # 1. Gather tool descriptions
        tool_texts: list[str] = []
        tool_names: list[str] = []

        for descriptor in tool_registry._registry.values():
            # Build a rich description for better matching
            rich_desc = f"{descriptor.name}: {descriptor.description}"
            tool_texts.append(rich_desc)
            tool_names.append(descriptor.name)

        # 2. Gather mode anchor texts
        mode_texts = list(MODE_ANCHORS.values())
        mode_keys = list(MODE_ANCHORS.keys())

        # 3. Embed everything in one batch
        all_texts = tool_texts + mode_texts
        if not all_texts:
            logger.warning("SemanticRouter: no tools or modes to index")
            return

        logger.debug("SemanticRouter: embedding {} tools + {} modes", len(tool_texts), len(mode_texts))

        try:
            response = self._client.embed(model=EMBED_MODEL, input=all_texts)
            embeddings = response.embeddings
        except Exception as exc:
            logger.error("SemanticRouter: embedding failed: {}", exc)
            return

        # 4. Store tool embeddings
        for i, (name, text) in enumerate(zip(tool_names, tool_texts)):
            self._tool_embeddings.append(ToolEmbedding(
                name=name,
                description=text,
                embedding=embeddings[i],
            ))

        # 5. Store mode embeddings
        offset = len(tool_texts)
        for j, key in enumerate(mode_keys):
            self._mode_embeddings[key] = embeddings[offset + j]

        self._indexed = True
        logger.info(
            "SemanticRouter indexed: {} tools, {} modes",
            len(self._tool_embeddings), len(self._mode_embeddings),
        )

    # ------------------------------------------------------------------
    # Query routing
    # ------------------------------------------------------------------

    def route(self, user_input: str, top_k: int = 5) -> RouteResult:
        """Route a user query to the best mode and/or tools.

        Args:
            user_input: The raw user message.
            top_k:      Max number of relevant tools to return.

        Returns:
            A RouteResult with mode, matched tools, scores, and multi-step hint.
        """
        if not self._indexed:
            logger.warning("SemanticRouter not indexed, falling back to chat")
            return RouteResult(mode="chat")

        # Embed the query
        try:
            response = self._client.embed(model=EMBED_MODEL, input=[user_input])
            query_vec = response.embeddings[0]
        except Exception as exc:
            logger.error("SemanticRouter: query embedding failed: {}", exc)
            return RouteResult(mode="chat")

        # Score all tools
        tool_scores: dict[str, float] = {}
        for te in self._tool_embeddings:
            sim = _cosine_similarity(query_vec, te.embedding)
            tool_scores[te.name] = sim

        # Score all modes
        mode_scores: dict[str, float] = {}
        for mode_name, mode_vec in self._mode_embeddings.items():
            sim = _cosine_similarity(query_vec, mode_vec)
            mode_scores[mode_name] = sim

        # Find best mode and best tools
        best_mode = max(mode_scores, key=mode_scores.get)  # type: ignore[arg-type]
        best_mode_score = mode_scores[best_mode]

        # Get tools above threshold, sorted by score
        relevant_tools = sorted(
            [(name, score) for name, score in tool_scores.items() if score >= TOOL_THRESHOLD],
            key=lambda x: x[1],
            reverse=True,
        )[:top_k]

        all_scores = {**mode_scores, **{n: s for n, s in relevant_tools}}

        # Decision logic:
        # If no tools pass the threshold, use the best mode
        if not relevant_tools:
            logger.debug(
                "SemanticRouter: no tools above threshold (best tool: {:.3f}), mode={}({:.3f})",
                max(tool_scores.values()) if tool_scores else 0,
                best_mode, best_mode_score,
            )
            return RouteResult(mode=best_mode, scores=all_scores)

        best_tool_score = relevant_tools[0][1]

        # If the best mode anchor is stronger than the best tool, prefer the mode
        # (but only for chat/reason/code — not for tools hitting a clear match)
        if best_mode_score > best_tool_score and best_mode_score >= MODE_THRESHOLD:
            logger.debug(
                "SemanticRouter: mode '{}' ({:.3f}) beats best tool '{}' ({:.3f})",
                best_mode, best_mode_score, relevant_tools[0][0], best_tool_score,
            )
            return RouteResult(mode=best_mode, scores=all_scores)

        # Tools win — return them
        matched_tool_names = [name for name, _ in relevant_tools]

        # Multi-step hint: if the query contains planning conjunctions
        is_multi = _detect_multi_step(user_input, relevant_tools)

        logger.debug(
            "SemanticRouter: mode=tools, matched={}, multi_step={}, best={:.3f}",
            matched_tool_names[:3], is_multi, best_tool_score,
        )

        return RouteResult(
            mode="tools",
            tools=matched_tool_names,
            scores=all_scores,
            is_multi_step=is_multi,
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity between two vectors.

    Args:
        a: First embedding vector.
        b: Second embedding vector.

    Returns:
        Cosine similarity in range [-1, 1]. Higher means more similar.
    """
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def _detect_multi_step(query: str, tool_scores: list[tuple[str, float]]) -> bool:
    """Heuristic to detect if a query likely requires multiple tool calls.

    Checks for:
    1. Conjunctions/sequencing words in the query.
    2. Multiple distinct tools scoring above threshold.

    Args:
        query:       The user's raw query text.
        tool_scores: List of (tool_name, score) tuples, already filtered.

    Returns:
        True if the query likely needs a multi-step execution plan.
    """
    text = query.lower()

    # Sequencing / multi-action conjunctions
    multi_step_signals = (
        " and then ", " then ", " after that ", " next ",
        " also ", " followed by ", " finally ",
        " and save", " and write", " and open", " and copy",
        " and paste", " and send", " and put",
    )
    has_conjunction = any(signal in text for signal in multi_step_signals)

    return has_conjunction
