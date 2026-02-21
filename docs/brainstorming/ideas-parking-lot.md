# Ideas Parking Lot

> Ideas that came up during brainstorming but aren't prioritized yet. Don't lose them, don't act on them yet.

---

## Architecture Ideas

- **LoRA adapters as modes:** Swap LoRA adapters for different contexts — work mode, creative mode, research mode. Same base model, different "personality" at near-zero switching cost.
- **Speculative decoding:** Use Orchestrator (1.5B) as a draft model to predict tokens, then verify with the larger specialist model. Could give 1.5–2× speedup on generation-heavy tasks.
- **Prompt caching across sessions:** Cache the system prompt KV state for reuse at start of each session — saves ~100ms per request.

## Capabilities

- **Proactive pattern recognition:** Dayzee observes recurring weekly patterns ("you always do a standup summary Monday morning") and proactively offers to automate them.
- **Dayzee teaching itself from documentation:** You say "learn how to control my Docker containers." Dayzee reads Docker docs, generates tool definitions, tests in a sandbox, proposes to you. Skill acquisition without writing code manually.
- **Meeting preparation:** Given a calendar event, automatically pull relevant notes, emails, and project files to brief you 10 minutes before.
- **Code review assistant:** Dayzee automatically reviews every commit you make (triggered by git hook) and surfaces potential issues in the background.
- **Second-brain integration:** Deep Obsidian vault integration — Dayzee reads and writes notes as a proper second brain, with bi-directional linking and tag awareness.

## Voice Ideas

- **Voice identity:** XTTS-v2 voice cloning from a 5-second audio sample. Dayzee speaks in a custom voice you design.
- **Emotional tone detection:** Detect if you sound frustrated or stressed (via audio features, not content) and adjust Dayzee's response style accordingly.
- **Conversation mode:** After wake word, stay in a conversational back-and-forth until you say "stop" — doesn't require re-triggering wake word for each exchange.

## Self-Improvement Ideas

- **Benchmark regression testing:** Before any self-modification goes live, run a fixed set of benchmark tasks and block the change if performance drops. The benchmark set is curated by you.
- **Dayzee explaining its own reasoning:** "Why did you choose to do it that way?" → Dayzee retrieves its own decision log for that interaction and explains the reasoning chain.
- **Multi-device sync:** Eventually sync memory (not model weights) across devices. Privacy concern: needs careful design. Maybe encrypt-then-sync to a local NAS rather than cloud.
- **Session reports:** Weekly digest: what did Dayzee help with this week, what succeeded, what failed, what it proposes to improve.

## Future Hardware

- **64 GB RAM upgrade:** Single biggest impact change. Unlocks 70B Q4 as Reasoner (3–6 t/s, significantly smarter), 14B QLoRA fine-tuning, comfortable running MoE models.
- **Second GPU (future):** Could keep Orchestrator on one GPU and specialists on another — no more VRAM budget juggling.
- **NPU (future):** If upgrading to a platform with NPU, offload embedding model and potentially small classification models there.

## UI Ideas

- **System tray integration:** Dayzee lives in the system tray, always accessible with a hotkey or icon click.
- **VS Code extension:** Native IDE integration — Dayzee sees your open editor, diff, and terminal without needing screenshots. Phase 5.
- **Overlay mode:** A minimal floating window that appears on hotkey, accepts input, disappears after response. Less than a full web UI.
- **Timeline view:** Visual history of what Dayzee has done — a scrollable log of actions, tool calls, and conversations organized by date.

---

*Last updated: February 2026*
