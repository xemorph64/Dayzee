# Research: Model Comparison & Recommendations

> *Benchmarks, tradeoffs, and recommendations for each specialist role on RTX 4050 (6GB VRAM) + 24GB RAM.*

---

## Hardware Context

| Resource | Value | Impact |
|----------|-------|--------|
| VRAM | 6 GB | Hard ceiling — determines which models fit fully on GPU |
| RAM | 24 GB | Allows CPU+GPU hybrid for larger models (~14B Q4) |
| CPU | i5-13th Gen | Handles partial CPU offload reasonably; not for heavy CPU inference |

**VRAM budget:**
- Orchestrator (always resident): ~2 GB
- Remaining for specialist: ~3.5–4 GB (can extend to RAM via hybrid)

---

## Qwen3 Family — Primary Recommendation (Updated)

Qwen3 models released after the initial architecture session are now the top candidates. They have a built-in **thinking mode** (`/think` and `/nothink` tokens) that makes the same model serve as both Chat Specialist and Reasoner depending on the task — reducing the need to swap models.

| Model | VRAM | Speed | Best For |
|-------|------|-------|----------|
| `qwen3:8b` Q5_K_M | ~6 GB (fits entirely) | ~20–30 t/s | **Daily driver** — coding, chat, tool calling, light reasoning |
| `qwen3:14b` Q4_K_M | ~9 GB hybrid | ~10–15 t/s | Deep reasoning, architecture review, complex debugging |
| `qwen3:30b-a3b` Q4_K_M | ~18 GB RAM | ~15–25 t/s | **MoE dark horse** — 30B-class reasoning at ~8B speed |
| `qwen3:4b` Q8 | ~4 GB | ~50–60 t/s | Router / orchestrator role |
| `qwen3:0.6b` Q8 | ~700 MB | ~120+ t/s | Ultra-fast classifier — if 4B feels too heavy for routing |

**Key Qwen3 features (confirmed via Phase 0 benchmarks):**
- **Thinking mode is ON by default in Ollama** — the model silently runs a reasoning chain before responding. This makes "hello" take ~15 seconds if you don't control it.
- **Control via `think` kwarg**, not `/think` text tokens: `ollama.chat(model=..., think=False)` or `think=True`. Prepending `/nothink` to the user message text does NOT reliably disable it in the Ollama Python client.
- Excellent tool calling and structured output (temperature 0, `think=False`)
- Strong reasoning with `think=True` — chain-of-thought runs internally, only final answer returned
- Multilingual, strong code capabilities

**Phase 0 benchmark results (Feb 2026, Dell + i5-13th Gen + RTX 4050 6GB, High Performance plan):**

| Model | Speed (think=False) | Reasoning (think=True) | Tool JSON |
|---|---|---|---|
| `qwen3:8b` | 23.4 t/s | ✓ correct | ✓ perfect JSON |
| `qwen2.5-coder:7b` | 26.1 t/s | ✗ (code model, expected) | ✓ perfect JSON |

**⚠️ Power plan matters:** Balanced power plan cuts speed to ~2-6 t/s. Always run on High Performance when using Ollama.

**Recommendation for Phase 1 (confirmed):** `qwen3:8b` as the single primary model. Pass `think=False` for chat, orchestration, and tool calls. Pass `think=True` for the Reasoner role. This avoids model swapping entirely until Phase 3.

---

## By Specialist Role

### Orchestrator (Always Loaded)

Needs to be tiny, fast, and good at classification. Not writing essays — classifying intent and routing.

| Model | Size | VRAM | Speed | Notes |
|-------|------|------|-------|-------|
| `qwen2.5:1.5b` Q8 | 1.5B | ~2 GB | ~80 t/s | **Recommended.** Best classification quality at this size |
| `llama3.2:3b` Q8 | 3B | ~3.5 GB | ~60 t/s | Better reasoning, uses more VRAM |
| `phi3.5-mini` Q4 | 3.8B | ~3 GB | ~50 t/s | Strong reasoning for size, but eats into specialist budget |

**Decision:** `qwen2.5:1.5b` Q8 — cheapest VRAM footprint, leaves headroom for specialists.

---

### Reasoner Specialist

Loaded on demand. Quality over speed — only invoked for genuinely hard tasks.

| Model | Size | VRAM | Speed | Reasoning Quality | Notes |
|-------|------|------|-------|------------------|-------|
| `qwen2.5:14b` Q4_K_M | 14B | ~9 GB hybrid | ~10–15 t/s | ⭐⭐⭐⭐ | **Recommended.** Excellent reasoning, fits hybrid |
| `deepseek-r1-distill-qwen:7b` Q6 | 7B | ~6 GB | ~20 t/s | ⭐⭐⭐⭐ | CoT reasoning baked in; strong for math and logic |
| `phi4:14b` Q4 | 14B | ~9 GB hybrid | ~10 t/s | ⭐⭐⭐ | Strong reasoning, less tested |
| `llama3.1:8b` Q5 | 8B | ~6 GB | ~20–25 t/s | ⭐⭐⭐ | Reliable baseline; less strong on multi-step reasoning |
| `mistral-nemo:12b` Q4 | 12B | ~7.5 GB hybrid | ~12 t/s | ⭐⭐⭐ | Good general reasoning |

**Primary recommendation (updated):** `qwen3:14b` Q4_K_M — newer Qwen3 generation with thinking mode built in. Better reasoning than Qwen2.5-14B.

**Dark horse:** `qwen3:30b-a3b` Q4 — MoE model, only activates ~3B parameters at inference time. Could give 30B-class reasoning at 8B-class speed if it fits the RAM budget (~18 GB total model size).

---

### Code Specialist

| Model | Size | VRAM | Speed | Code Quality | Notes |
|-------|------|------|-------|-------------|-------|
| `qwen2.5-coder:7b` Q8 | 7B | ~8 GB | ~20–25 t/s | ⭐⭐⭐⭐⭐ | **Recommended.** Top benchmark scores for 7B code models |
| `codellama:7b` Q8 | 7B | ~7.5 GB | ~20 t/s | ⭐⭐⭐ | Older, outclassed by Qwen Coder |
| `deepseek-coder:6.7b` Q8 | 6.7B | ~7 GB | ~22 t/s | ⭐⭐⭐⭐ | Strong alternative |

**Upgrade path (after RAM upgrade):** `qwen2.5-coder:32b` Q4_K_M — significantly better on complex refactoring and architecture tasks.

---

### Chat Specialist

Fast responses, good general quality. Won't be asked to solve hard problems.

| Model | Size | VRAM | Speed | Notes |
|-------|------|------|-------|-------|
| `qwen3:8b` Q5_K_M | 7B | ~6 GB | ~20–30 t/s | **Recommended (updated).** Built-in thinking mode, excellent tool calling |
| `qwen2.5:7b` Q4_K_M | 7B | ~4.5 GB | ~40–50 t/s | Previous recommendation — still solid, slightly faster |
| `llama3.2:3b` Q8 | 3B | ~3.5 GB | ~60 t/s | Faster, slightly lower quality |
| `gemma2:9b` Q4 | 9B | ~5.5 GB | ~25–30 t/s | Good quality, slightly slower |

**Fine-tuned future version:** After Phase 6, this slot is replaced by a QLoRA-trained model on your own interactions.

**Phase 1 simplification:** In Phase 1, `qwen3:8b` serves as both Orchestrator and Chat Specialist — one model handles everything using `/think` mode for hard tasks and `/nothink` for quick responses. The full specialist team is assembled in Phase 3.

---

### Vision Module

| Model | Size | VRAM | Speed | Notes |
|-------|------|------|-------|-------|
| `moondream2` | ~1.8B | ~2.5 GB | ~30 t/s | **Recommended for basic use.** Lightweight, fast |
| `llava:7b` Q4 | 7B | ~5 GB | ~15 t/s | Better accuracy, larger footprint |
| `llava-phi3` | 4B | ~3.5 GB | ~25 t/s | Good balance of quality and size |

---

## MoE Models: Special Case

Mixture-of-Experts models don't behave like dense models — they have a large total parameter count but only activate a small fraction for each token.

| Model | Total Params | Active Params | Total VRAM+RAM | Inferred Speed |
|-------|-------------|--------------|----------------|---------------|
| `qwen3:30b-a3b` Q4 | 30B | ~3B | ~18 GB RAM | ~20–30 t/s |

**Recommendation:** Worth benchmarking on this hardware. If it fits in 24 GB RAM with Orchestrator loaded, it could be the best Reasoner option with near-8B speed and 30B-class quality.

---

## Benchmark Template

When testing a new model candidate, run through this checklist:

```
[ ] Speed test: prompt "What is the capital of France?" → measure tokens/sec
[ ] Reasoning: multi-step logic problem (e.g., river crossing puzzle)
[ ] Code: write a Python function to parse a CSV with edge cases
[ ] Tool calling: present a tool schema, ask a question that requires using it
[ ] Context following: 3000-token document, ask specific detail question
[ ] Your style: ask it to explain something the way you'd want it explained
[ ] Accuracy: 10 factual questions in your domain → count correct
```

---

## Models to Benchmark in Phase 0 (Priority Order)

| Model | Priority | Why |
|-------|---------|-----|
| `qwen3:8b` | **Day 1** | Primary candidate — test speed + quality first |
| `qwen2.5-coder:7b` | **Day 1** | Code specialist candidate — compare to qwen3:8b for code |
| `qwen3:4b` | **Day 1** | Router model candidate — test classification speed |
| `qwen3:30b-a3b` | Day 2–3 | MoE dark horse — test if it fits in 24GB and the speed is viable |
| `qwen3:14b` | Day 2–3 | Deep reasoner candidate |
| `deepseek-r1-distill-qwen:7b` | Low | CoT reasoning alternative if qwen3 doesn't impress |
| `phi4:14b` | Low | Worth checking reasoning benchmarks |

---

*Last updated: February 2026*
*See [DECISIONS.md ADR-006](../DECISIONS.md#adr-006-primary-model-selection) for current decisions*
