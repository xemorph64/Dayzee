# Component: Orchestrator / Router

> *The always-resident small model that classifies intent and coordinates the specialist team.*

---

## Role

The Orchestrator is Dayzee's prefrontal cortex — it never does the actual reasoning, coding, or device control itself. Its job is to understand what you're asking, decide which specialist is best suited to handle it, and coordinate multi-step tasks across multiple specialists.

**Model:** `qwen2.5:1.5b` (Q8, ~2 GB VRAM) — always loaded, always ready.
**Why small?** Speed. The Orchestrator needs to respond in milliseconds. A 1.5B model processes intent in ~50ms — unnoticeable.

---

## What the Orchestrator Does

```
Receives user input (text or voice)
    ↓
1. CLASSIFY INTENT
   - What kind of task is this? (reasoning / code / chat / device / vision)
   - What's the complexity? (quick answer / multi-step plan / deep reasoning)
   - Is there ambiguity that needs clarification before acting?
    ↓
2. RETRIEVE CONTEXT
   - Query memory system for relevant context
   - Inject into specialist's prompt
    ↓
3. PLAN (for complex tasks)
   - Break multi-step tasks into ordered steps
   - Identify dependencies between steps
   - Determine which specialist handles each step
    ↓
4. DISPATCH
   - Load the appropriate specialist (if not cached)
   - Pass context + task
    ↓
5. COORDINATE HANDOFFS (multi-specialist tasks)
   - Pass output from Specialist A as input to Specialist B
   - Aggregate results from parallel specialists
    ↓
6. SYNTHESIZE RESPONSE
   - Combine specialist outputs into a coherent response
   - Format appropriately for the interface (voice vs text)
```

---

## Intent Classification

The Orchestrator classifies every input into a structured intent schema:

```python
@dataclass
class Intent:
    task_type: Literal[
        "quick_chat",       # casual Q&A, no tools needed
        "deep_reasoning",   # complex analysis, planning, brainstorming  
        "code_task",        # write, debug, explain, refactor code
        "device_control",   # open app, manage files, system ops
        "vision_task",      # analyze screenshot, read UI
        "memory_op",        # remember X, what did I say about Y
        "meta_task",        # questions about Dayzee itself
        "multi_step",       # orchestrator plans steps across specialists
    ]
    complexity: Literal["instant", "standard", "deep"]
    tools_likely_needed: list[str]
    needs_clarification: bool
    clarification_question: Optional[str]
    ambiguity_note: Optional[str]
```

---

## Routing Logic

```python
# Simplified routing table
ROUTING = {
    "quick_chat":      ChatSpecialist,
    "deep_reasoning":  ReasoningSpecialist,     # only when needed
    "code_task":       CodeSpecialist,
    "device_control":  DeviceController,
    "vision_task":     VisionModule,
    "memory_op":       MemorySystem,             # no model needed
    "meta_task":       ReasoningSpecialist,      # reads own source + docs
    "multi_step":      Orchestrator.plan_and_dispatch,
}
```

For `"quick_chat"` with `"instant"` complexity — the Orchestrator can answer directly from its own 1.5B model, saving the load time of the Chat Specialist entirely.

---

## Multi-Specialist Task Coordination

Example: *"Look at my screen and fix the error in my code"*

```
Orchestrator:
  plan:
    step 1:
      specialist: VisionModule
      task: "Capture screenshot, identify the error message and relevant code"
    step 2:
      specialist: CodeSpecialist
      task: "Given this error (step 1 output) and code context, provide the fix"
      depends_on: step 1
    step 3:
      specialist: DeviceController
      task: "Apply the fix to the file"
      depends_on: step 2
      tier: 2  # requires confirmation
```

LangGraph subgraph invocations handle the step dependencies natively.

---

## Fallback Handling

When the Orchestrator misclassifies:

1. **Specialist rejects the task** → Orchestrator re-routes to a more appropriate specialist
2. **User signals wrong specialist was used** ("I wanted you to actually run that, not just explain it") → Orchestrator logs the misclassification, re-routes, and updates its routing heuristics
3. **Ambiguous input** → Orchestrator asks a single clarifying question before dispatching
4. **All specialists fail** → Orchestrator surfaces the failure clearly with what it tried and why it failed

---

## Why Always-Resident

The Orchestrator handles the first ~100ms of every interaction. If it had to load from disk, every request would have a multi-second delay before Dayzee even *starts* thinking.

At ~2 GB VRAM, it's cheap to keep permanently loaded. The specialists (7B–14B) are loaded on demand and evicted after their keep-alive TTL.

---

*Component status: 🟡 Designed — implementation in Phase 1*
*Decision: [ADR-001](../DECISIONS.md#adr-001-multi-model-specialist-architecture-vs-single-large-model), [ADR-002](../DECISIONS.md#adr-002-langgraph-as-orchestration-framework)*
*Last updated: February 2026*
