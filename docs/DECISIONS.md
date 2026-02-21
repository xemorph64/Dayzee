# Architecture Decision Records (ADRs)

> Every major decision made about Dayzee, with context and reasoning.
> Format: **Context** → **Decision** → **Consequences**

---

## ADR-001: Multi-Model Specialist Architecture vs Single Large Model
**Date:** February 2026
**Status:** ✅ Decided

### Context
The initial idea was to run a single large model (70B) as the "brain." On RTX 4050 (6GB VRAM), a 70B model at Q4_K_M requires ~40GB memory — meaning heavy CPU offloading, resulting in ~1 token/second inference speed. This is too slow for interactive use.

### Decision
Use a **multi-model specialist system**: a permanently resident small orchestrator (1.5B) routes each request to a purpose-fit specialist (7B–14B). Only the needed specialist is loaded at any time.

### Consequences
- ✅ Most tasks run at 20–60 t/s instead of 1 t/s
- ✅ Each specialist can be independently upgraded
- ✅ Total active VRAM stays under 9GB
- ✅ Architecture is hardware-appropriate now and scales gracefully with a RAM upgrade
- ⚠️ More complex routing logic to build and maintain
- ⚠️ Context not shared between specialists natively (must be passed explicitly via LangGraph state)

---

## ADR-002: LangGraph as Orchestration Framework
**Date:** February 2026
**Status:** ✅ Decided

### Context
Options considered for orchestration:
- **LangChain** — too opinionated, heavy, hard to control low-level behavior
- **Custom Python** — full control, but rebuilding primitives (state, streaming, checkpointing)
- **LangGraph** — graph-based state machine, primitives like `interrupt()` and streaming are native
- **CrewAI / AutoGen** — higher-level multi-agent, but less control over individual tool execution

### Decision
**LangGraph** with Python.

### Consequences
- ✅ `interrupt()` is a native construct — security gates are real execution pauses, not prompt tricks
- ✅ SQLite checkpointer gives free episodic memory / session persistence
- ✅ Streaming support built in (critical for voice: speak before fully generating)
- ✅ Composable subgraphs — each specialist is a LangGraph subgraph
- ⚠️ Steeper learning curve than plain LangChain
- ⚠️ Fewer tutorials/examples than LangChain

---

## ADR-003: Inference Backend — Ollama
**Date:** February 2026
**Status:** ✅ Decided

### Context
Options:
- **llama.cpp directly** (via llama-cpp-python) — maximum control, but no model management, no hot-swapping
- **Ollama** — wraps llama.cpp, provides model management, REST API compatible with OpenAI spec
- **vLLM** — higher throughput in server mode, but designed for CUDA batch inference, more complex setup

### Decision
**Ollama** as the inference backend, with OpenAI-compatible API at `localhost:11434`.

### Consequences
- ✅ Simple model management (`ollama pull model-name`)
- ✅ `--n-gpu-layers` auto-tuned per model for optimal GPU/CPU split
- ✅ OpenAI-compatible — easy to swap providers later (or add cloud API fallback)
- ✅ Keep-alive TTL per model avoids constant reload overhead
- ⚠️ Less raw control than llama.cpp directly
- ⚠️ Ollama adds ~100ms overhead vs direct llama.cpp calls

---

## ADR-004: Security Gates Enforced in Code, Not Prompts
**Date:** February 2026
**Status:** ✅ Decided

### Context
How should Dayzee decide if an action is safe? Two approaches:
- **Prompt-based:** Tell the LLM "you should confirm before deleting files" in the system prompt
- **Code-based:** Every tool has a `tier: int` field; LangGraph middleware enforces the tier before execution

### Decision
**Code-based gates only.** The LLM is never trusted to make security decisions.

### Consequences
- ✅ Prompt injection attacks cannot bypass security — the gate is in code
- ✅ Behavior is predictable and auditable
- ✅ LLM cannot be convinced to lower its own permission requirements
- ✅ `interrupt()` creates a genuine execution pause — the agent literally stops until the human approves
- ⚠️ More upfront engineering work to classify and register every tool with correct tier

---

## ADR-005: Self-Modification Requires Tier 3 + Git Versioning
**Date:** February 2026
**Status:** ✅ Decided

### Context
Dayzee is capable of reading and modifying its own source code. The question is: how much autonomy does it get?

Options:
- **Full autonomy** — Dayzee modifies itself freely (dangerous — could lower own security, introduce bugs)
- **Propose only** — Dayzee suggests changes, human applies them manually (safe but slow)
- **Gated apply** — Dayzee proposes a diff, human reviews and approves, Dayzee applies it (balanced)

### Decision
**Gated apply** with these constraints:
- All self-modifications are Tier 3 (require secondary auth — PIN or TOTP)
- Dayzee presents the exact diff before applying
- Original file backed up before every modification
- Every change is a git commit with an AI-written message explaining the reasoning
- `security.py` and the tier gate logic are **hardcoded read-only** — Dayzee cannot modify them under any circumstances

### Consequences
- ✅ Dayzee can genuinely improve itself over time
- ✅ You maintain full oversight with audit trail
- ✅ One-click rollback via git
- ✅ Security module is immutable — no way to lower own permissions
- ⚠️ Requires a git repo to be initialized in the project from day one

---

## ADR-006: Primary Model Selection
**Date:** February 2026
**Status:** ✅ Decided (subject to benchmarking)

### Context
Multiple viable models for each specialist role on the available hardware (24 GB RAM, 6 GB VRAM).

### Decision

| Role | Model | Quantization | Why |
|------|-------|-------------|-----|
| Orchestrator | `qwen2.5:1.5b` | Q8 | Tiny, fast, always resident, good at classification |
| Reasoner | `qwen2.5:14b` | Q4_K_M | Best reasoning quality that fits on hybrid CPU+GPU |
| Code | `qwen2.5-coder:7b` | Q8 | Specialized for code, fits in VRAM |
| Chat | `qwen2.5:7b` | Q4_K_M | Fast, good general quality |
| Vision | `moondream2` or `llava:7b` | Q4 | Smallest viable vision model |

**Dark horse to evaluate:** `qwen3:30b-a3b` (MoE — only 3B params active at a time, 30B quality, 8B speed)

### Consequences
- Model selection is soft — everything is a config value, not hardcoded
- Benchmark results may change the choices (see [model-comparison.md](research/model-comparison.md))

---

## ADR-007: Memory Architecture — ChromaDB + SQLite, No External Services
**Date:** February 2026
**Status:** ✅ Decided

### Context
Options ranged from managed vector databases (Pinecone, Weaviate) to local-only solutions.

### Decision
All memory local:
- **ChromaDB** for semantic/vector memory (Python-native, no server needed)
- **SQLite** via LangGraph checkpointer for episodic memory
- **No external memory services** — fits the local-first principle

### Consequences
- ✅ Zero external dependencies for memory
- ✅ Data stays local
- ✅ No API costs or outages
- ⚠️ ChromaDB has scaling limits (fine for personal use, not for thousands of users)

---

## ADR-008: Start With Custom Python, Migrate to LangGraph in Phase 3
**Date:** February 2026
**Status:** ✅ Decided

### Context
The architecture specifies LangGraph as the orchestration framework. The question is: should Phase 1 use LangGraph from day one, or start simpler?

Options:
- **LangGraph from day one** — consistent with final architecture, but steep learning curve alongside building everything else
- **Custom Python first** — simpler to understand, debug, and teach; migrate to LangGraph when complexity demands it

### Decision
**Custom Python for Phases 1–2.** Migrate to LangGraph in Phase 3 when multi-step planning, `interrupt()` security gates, and state persistence are needed.

Phase 1 orchestration is a simple Python function:
```python
user_input → brain.chat() → parse tool call → execute → feed result back → final response
```

This is straightforward Python that any student can read and debug. LangGraph's value (`interrupt()`, subgraphs, streaming, checkpointing) only appears in Phase 3+ features.

### Consequences
- ✅ Phase 1 code is simple and learnable
- ✅ Each component can be tested independently
- ✅ First heartbeat achievable in Days 3–4
- ⚠️ Phase 3 requires a migration: custom loop → LangGraph graph
- ⚠️ Some Phase 1 patterns may need refactoring during migration

---

## ADR-009: Project-Aware Mode — `.jarvis/` Folder Per Project
**Date:** February 2026
**Status:** ✅ Decided

### Context
Dayzee needs project-specific memory. Options:
- **Global memory only** — all project context stored in the main ChromaDB; filtered by project tag
- **Per-project `.jarvis/` folder** — hidden folder inside each project directory with project-specific memory files
- **External project database** — separate DB file per project stored in Dayzee's data directory

### Decision
**`.jarvis/` folder per project directory.** When Dayzee starts and detects a project context, it reads from and writes to `.jarvis/` in the current working directory.

```
your-project/.jarvis/
├── project_profile.json    ← auto-detected stack, structure
├── session_history.json    ← past Dayzee conversations for this project
├── decisions.md            ← architecture decisions from sessions
├── known_issues.md         ← tracked bugs/problems
├── codebase_map.json       ← auto-generated code structure
└── todo.md                 ← open tasks
```

### Consequences
- ✅ Project memory is portable — travels with the codebase
- ✅ Version-controllable (can commit `project_profile.json` if desired)
- ✅ Clean separation — switching projects switches memory context automatically
- ✅ Works with any project, no configuration needed
- ⚠️ Need a sensible default for `.gitignore` (session history is personal; profile is shareable)
- ⚠️ Need to handle the case where no `.jarvis/` folder exists yet (first time in a project)

---

## Open Decisions (Not Yet Made)

| ID | Decision Needed | Options | Deadline |
|----|----------------|---------|---------|
| ADR-008 | Wake word / name | "Dayzee", "Hey Dayzee", something else | Before voice build |
| ADR-009 | Primary interface for Phase 1 | Terminal (`rich`) vs minimal web UI | Start of Phase 1 |
| ADR-010 | Proactive monitoring default | On (alerts automatically) vs Off (only when asked) | Phase 5 |
| ADR-011 | Internet access policy | Local-only vs allow web search | Phase 1 |
| ADR-012 | Custom voice | Generic Piper voice vs XTTS-v2 cloned voice | Phase 2 |

---

*Last updated: February 2026*
