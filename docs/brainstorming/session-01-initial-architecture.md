# Session 01: Initial Architecture & Hardware Reality Check

**Date:** February 20, 2026
**Topic:** Starting fresh — what can actually run on this hardware, and what should the system look like?
**Status:** 🟢 Decided

---

## Context

Starting point: wanted to build a JARVIS-style personal AI agent. Initial instinct was to run a large 70B model locally for maximum intelligence. Session 01 was a reality check on that idea and the birth of the actual architecture.

---

## Key Ideas Explored

### The 70B Misconception
The initial assumption — "bigger model = smarter assistant" — broke immediately against hardware constraints:

| Model | Quantization | VRAM Needed | RAM Needed | Speed on 4050 |
|-------|-------------|-------------|-----------|--------------|
| 70B | Q4_K_M | ~40 GB | ~42 GB+ | Unusable (~1 t/s) |
| 70B | Q2_K | ~25 GB | ~30 GB+ | Very slow, poor quality |
| 14B | Q4_K_M | ~8–9 GB | ~12 GB | ✅ Workable (~10–15 t/s) |
| 8B | Q5_K_M | ~6 GB | ~8 GB | ✅ Fast (~20–30 t/s) |

**Conclusion:** A 70B model is largely useless on 6GB VRAM. All the reasoning behind the architecture flows from accepting this.

### The Specialist Team Insight
Instead of "one genius," think like an organization: a small fast coordinator who knows who to call, and specialists who are expert at their domain. This leads directly to the multi-model architecture.

- Orchestrator: tiny, always-on, handles routing
- Specialists: loaded on demand, tuned for their domain
- Only one heavy model in VRAM at a time

### Hardware Sweet Spot
```
RTX 4050 (6 GB VRAM) sweet spot:
├── 7B–8B models   → Q4_K_M fits fully in VRAM, 15–30 t/s  ✅
├── 13B–14B        → Q4 needs hybrid CPU+GPU, 8–15 t/s     ✅
├── 24–34B         → Heavy offloading, 2–5 t/s              ⚠️
└── 70B            → Mostly CPU, 0.5–2 t/s                  ❌
```

### MoE Dark Horse
Mixture-of-Experts models (like `Qwen3-30B-A3B`) activate only a fraction of parameters per token. A 30B MoE model might activate only 3B parameters at inference time — potentially giving 30B-quality reasoning at 8B-class speed. Flagged for benchmarking.

---

## Decisions Made This Session

| Decision | Choice | Reasoning |
|----------|--------|-----------|
| Model size strategy | Multi-specialist, 7B–14B per specialist | 70B unusable on 6GB VRAM |
| Inference backend | Ollama | Best balance of control, ease, OpenAI API compatibility |
| Orchestration | LangGraph | `interrupt()` for security gates, sqlite checkpointer, streaming |
| Primary language | Python | Best ecosystem for LLM tooling |
| Security model | Code-based tier gates, not prompts | LLM cannot be trusted to make security decisions |
| Device control | Layered: pywinauto → win32api → PowerShell → pyautogui | Accessibility API first, pixel fallback as last resort |
| Memory | ChromaDB (semantic) + SQLite (episodic) | Local-first, no external services |

---

## Open Questions From This Session

- [x] How much RAM? → Confirmed 24 GB *(answered before Session 02)*
- [ ] Top 5 use cases? → Still open
- [ ] Wake word? → Still open
- [ ] Primary interface: terminal vs web?
- [ ] Always-on vs on-demand?

---

## Raw Notes

The multi-model architecture came from the realization that a company doesn't hire one person who knows everything — it hires specialists and a manager who knows who to call. The Orchestrator is the manager. The specialists are the departments.

The security model insight: every AI agent demo that "has device control" is actually scary because there's no permission system — the model just decides what it can do. Putting the security gates in code (not prompts) means no amount of prompt injection or jailbreaking can bypass them. The `interrupt()` primitive in LangGraph makes this clean.

LangGraph won over custom Python because the two things that are hardest to build from scratch — stateful streaming and execution pause/resume — are native primitives there.

---

*Session lead: AI-assisted brainstorming*
*Decisions logged in [DECISIONS.md](../DECISIONS.md): ADR-001 through ADR-007*
