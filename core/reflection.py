"""
core/reflection.py — Periodic reflection cycle for self-improvement.

After every N interactions (default: 25), Dayzee reviews recent feedback
and performance data, then generates improvement proposals. The reflection
cycle:

  1. Gathers recent negative feedback (👎 and ✏️ entries).
  2. Reads the current self-model.
  3. Asks the reasoner model to analyse patterns and propose changes.
  4. Queues proposals for human review.
  5. Updates the self-model with observations.

Usage:
    from core.reflection import ReflectionEngine

    engine = ReflectionEngine(cfg, brain, feedback_store, self_model)
    proposals = engine.reflect()  # Returns list of improvement proposals
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from loguru import logger

from core.brain import Brain
from core.config import DayzeeConfig
from core.self_model import SelfModel
from memory.feedback import FeedbackStore


# ---------------------------------------------------------------------------
# Improvement proposal
# ---------------------------------------------------------------------------

@dataclass
class ImprovementProposal:
    """A structured suggestion for self-improvement.

    Attributes:
        category:    What type of improvement (prompt, code, config, behaviour).
        description: Plain-English summary of the proposed change.
        reasoning:   Why this change is expected to improve performance.
        file_path:   Optional file to modify (for code changes).
        diff_hint:   Optional text describing what to change.
        priority:    1 (low) to 5 (critical).
        status:      'pending', 'approved', 'applied', 'rejected'.
        created_at:  ISO timestamp when proposed.
    """

    category: str = "behaviour"
    description: str = ""
    reasoning: str = ""
    file_path: Optional[str] = None
    diff_hint: Optional[str] = None
    priority: int = 3
    status: str = "pending"
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))


# ---------------------------------------------------------------------------
# Reflection Engine
# ---------------------------------------------------------------------------

REFLECTION_INTERVAL = 25  # Reflect every N interactions
MIN_FEEDBACK_FOR_REFLECTION = 3  # Need at least this many feedback entries

_REFLECTION_PROMPT = """You are Dayzee, an AI assistant analysing your own performance.

## Your Current Self-Model:
{self_model_summary}

## Recent Negative Feedback (responses users disliked):
{negative_feedback}

## Recent Positive Feedback (responses users liked):
{positive_feedback}

## Feedback Statistics:
- Total feedback entries: {total}
- Positive (👍): {up} ({up_pct}%)
- Negative (👎): {down} ({down_pct}%)
- Corrections (✏️): {edit}

## Task:
Analyse the feedback patterns and propose 1-3 concrete improvements.
For each proposal, respond in this exact format:

PROPOSAL:
- Category: [prompt|code|config|behaviour]
- Priority: [1-5]
- Description: [one-line summary]
- Reasoning: [why this will help]
- File: [file to modify, or "none"]
- Change: [what specifically to change, or "none"]

Focus on patterns, not individual responses. Be specific and actionable.
If the feedback is overwhelmingly positive, say "NO_CHANGES_NEEDED" and explain why.
"""


class ReflectionEngine:
    """Periodic self-reflection and improvement proposal generator.

    Attributes:
        config:         Root DayzeeConfig.
        brain:          Brain instance for LLM calls.
        feedback_store: FeedbackStore for reading user ratings.
        self_model:     SelfModel for reading/updating the self-description.
        _interaction_count: Counter tracking interactions since last reflection.
        _proposals:     List of pending improvement proposals.
    """

    def __init__(
        self,
        config: DayzeeConfig,
        brain: Brain,
        feedback_store: FeedbackStore,
        self_model: SelfModel,
    ) -> None:
        """Initialise the reflection engine.

        Args:
            config:         Loaded DayzeeConfig.
            brain:          Brain instance for reasoning calls.
            feedback_store: FeedbackStore for reading feedback data.
            self_model:     SelfModel for context and updates.
        """
        self.config = config
        self.brain = brain
        self.feedback_store = feedback_store
        self.self_model = self_model
        self._interaction_count = 0
        self._proposals: list[ImprovementProposal] = []
        logger.debug("ReflectionEngine ready | interval={}", REFLECTION_INTERVAL)

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def tick(self) -> Optional[list[ImprovementProposal]]:
        """Increment the interaction counter and trigger reflection if due.

        Call this after every user interaction. When the counter reaches
        REFLECTION_INTERVAL, a reflection is triggered automatically.

        Returns:
            List of new proposals if reflection was triggered, None otherwise.
        """
        self._interaction_count += 1

        if self._interaction_count >= REFLECTION_INTERVAL:
            stats = self.feedback_store.summary()
            if stats["total"] >= MIN_FEEDBACK_FOR_REFLECTION:
                self._interaction_count = 0
                return self.reflect()
            else:
                logger.debug(
                    "Reflection skipped — insufficient feedback ({}/{})",
                    stats["total"],
                    MIN_FEEDBACK_FOR_REFLECTION,
                )
                self._interaction_count = 0

        return None

    def reflect(self) -> list[ImprovementProposal]:
        """Run the full reflection cycle.

        Gathers feedback data, asks the reasoner to analyse patterns,
        parses proposals, and updates the self-model.

        Returns:
            List of ImprovementProposal objects (may be empty).
        """
        logger.info("Starting reflection cycle...")

        # Gather data
        stats = self.feedback_store.summary()
        negative = self.feedback_store.get_negative(n=15)
        positive = self.feedback_store.get_positive(n=10)
        self_model_summary = self.self_model.summary()

        # Format feedback for the prompt
        neg_text = self._format_feedback_entries(negative)
        pos_text = self._format_feedback_entries(positive)

        total = stats["total"] or 1  # avoid division by zero
        prompt = _REFLECTION_PROMPT.format(
            self_model_summary=self_model_summary,
            negative_feedback=neg_text or "(none)",
            positive_feedback=pos_text or "(none)",
            total=stats["total"],
            up=stats["up"],
            up_pct=round(stats["up"] / total * 100),
            down=stats["down"],
            down_pct=round(stats["down"] / total * 100),
            edit=stats["edit"],
        )

        # Ask the reasoner to analyse
        try:
            response_tokens = list(self.brain.think(prompt))
            response = "".join(response_tokens)
        except Exception as exc:  # noqa: BLE001
            logger.error("Reflection LLM call failed: {}", exc)
            return []

        # Parse proposals from the response
        proposals = self._parse_proposals(response)

        if proposals:
            self._proposals.extend(proposals)
            logger.info("Reflection produced {} proposal(s)", len(proposals))

            # Update self-model feedback stats
            self.self_model.update_feedback_stats(stats)
        else:
            logger.info("Reflection found no changes needed")

        return proposals

    def get_pending_proposals(self) -> list[ImprovementProposal]:
        """Return all pending (unapproved) improvement proposals.

        Returns:
            List of proposals with status 'pending'.
        """
        return [p for p in self._proposals if p.status == "pending"]

    def approve_proposal(self, index: int) -> Optional[ImprovementProposal]:
        """Mark a proposal as approved.

        Args:
            index: Zero-based index into the pending proposals list.

        Returns:
            The approved proposal, or None if the index is invalid.
        """
        pending = self.get_pending_proposals()
        if 0 <= index < len(pending):
            pending[index].status = "approved"
            return pending[index]
        return None

    def reject_proposal(self, index: int) -> Optional[ImprovementProposal]:
        """Mark a proposal as rejected.

        Args:
            index: Zero-based index into the pending proposals list.

        Returns:
            The rejected proposal, or None if the index is invalid.
        """
        pending = self.get_pending_proposals()
        if 0 <= index < len(pending):
            pending[index].status = "rejected"
            return pending[index]
        return None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _format_feedback_entries(self, entries: list[dict]) -> str:
        """Format feedback entries into a readable string for the LLM.

        Args:
            entries: List of feedback dicts from FeedbackStore.

        Returns:
            Formatted multi-line string.
        """
        if not entries:
            return ""

        lines = []
        for e in entries[:15]:  # Cap at 15 entries
            rating = e.get("rating", "?")
            user_q = e.get("user_input", "")[:100]
            assistant_a = e.get("assistant_response", "")[:200]
            correction = e.get("correction", "")
            line = f"[{rating}] User: {user_q}\n     Dayzee: {assistant_a}"
            if correction:
                line += f"\n     Correction: {correction}"
            lines.append(line)

        return "\n\n".join(lines)

    def _parse_proposals(self, response: str) -> list[ImprovementProposal]:
        """Parse improvement proposals from the LLM's reflection response.

        Looks for PROPOSAL: blocks in the response text.

        Args:
            response: The full LLM response text.

        Returns:
            List of parsed ImprovementProposal objects.
        """
        if "NO_CHANGES_NEEDED" in response:
            return []

        proposals = []
        blocks = response.split("PROPOSAL:")

        for block in blocks[1:]:  # Skip text before first PROPOSAL:
            proposal = ImprovementProposal()

            for line in block.strip().splitlines():
                line = line.strip().lstrip("- ")
                if line.lower().startswith("category:"):
                    proposal.category = line.split(":", 1)[1].strip().lower()
                elif line.lower().startswith("priority:"):
                    try:
                        proposal.priority = int(line.split(":", 1)[1].strip()[0])
                    except (ValueError, IndexError):
                        proposal.priority = 3
                elif line.lower().startswith("description:"):
                    proposal.description = line.split(":", 1)[1].strip()
                elif line.lower().startswith("reasoning:"):
                    proposal.reasoning = line.split(":", 1)[1].strip()
                elif line.lower().startswith("file:"):
                    val = line.split(":", 1)[1].strip()
                    proposal.file_path = val if val.lower() != "none" else None
                elif line.lower().startswith("change:"):
                    val = line.split(":", 1)[1].strip()
                    proposal.diff_hint = val if val.lower() != "none" else None

            if proposal.description:
                proposals.append(proposal)

        return proposals
