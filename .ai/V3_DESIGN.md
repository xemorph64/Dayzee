# Orchestrator V3 — Design Document

**Created:** Feb 23, 2026 (Session 7)
**Status:** Design Complete → Programmatic Tool-Calling Foundation Implemented (Session 7)
**Reference:** `docs/REFERENCE.md` (OpenClaw / ClawBot architecture)

---

## 1. Problem Statement

Dayzee V2 (semantic router + LLM planner) routes correctly to tools but fails
on complex compound queries like:

> "Search for hackathons near me and save the results to a notepad file"

**Root cause:** The LLM gets ONE massive prompt containing:
- All 41 tool schemas (~3,000 tokens)
- The user query
- Instructions to simultaneously understand, plan, AND produce structured JSON

This is asking a 7-8B model to do 3 jobs at once. It often:
- Misidentifies the intent
- Picks wrong tools
- Produces malformed JSON plans
- Misses implicit constraints (e.g. "near me" implies location data)

---

## 2. OpenClaw Analysis — What to Steal vs. Skip

### What We're Adopting (adapted for local hardware)

| OpenClaw Concept | Dayzee V3 Adaptation |
|---|---|
| **4-stage pipeline** (Understand→Plan→Execute→Respond) | Same split, 4 separate LLM calls |
| **UnderstandingResult** (structured intent + entities + constraints) | Single JSON output from understand stage |
| **DAG-based plans** with dependency tracking | Sequential plan with `$PREV`/`$STEP_N` refs (no true parallelism yet) |
| **Act/Observe/Reflect per step** | Lightweight reflect: error classification + retry logic |
| **PlanCritic** (validates plan before execution) | Inline validation in planner (cheaper than separate LLM call) |
| **Error classification** (wrong_tool, bad_params, etc.) | Adopted directly |
| **Response composer** (uses execution data, not re-interprets query) | Final LLM call gets tool results, not raw query |

### What We're Skipping (not applicable to local)

| OpenClaw Feature | Why Skip |
|---|---|
| Multi-model routing (GPT-4o for planning, Haiku for classification) | We have 1 GPU, 1 model at a time |
| Async-first / LangGraph state machine | We're sync/streaming, Python generators |
| Docker sandbox for code execution | Already have subprocess sandboxing |
| Cost governor / budget tracking | No API costs — local inference only |
| MCP server integration | Future work, not V3 scope |
| 5-stage understanding pipeline | Collapsed into 1 focused LLM call |
| Plan caching / retrieval | Premature optimization — plans are cheap |

---

## 3. V3 Architecture — 4-Stage Pipeline

```
┌────────────┐     ┌──────────┐     ┌───────────┐     ┌──────────┐
│ UNDERSTAND │ ──► │   PLAN   │ ──► │  EXECUTE  │ ──► │ RESPOND  │
│            │     │          │     │           │     │          │
│ Intent     │     │ DAG of   │     │ Act       │     │ Compose  │
│ Entities   │     │ ToolSteps│     │ Observe   │     │ natural  │
│ Complexity │     │ validated│     │ Reflect   │     │ response │
│ Constraints│     │          │     │ (per step)│     │          │
└────────────┘     └──────────┘     └───────────┘     └──────────┘
     │                  │                 │                 │
  1 LLM call       0-1 LLM calls    N tool calls      1 LLM call
  (qwen3:8b)       (skip for         + N reflect      (qwen3:8b)
                    simple tasks)     checks
```

### Stage Details

#### Stage 1: UNDERSTAND (`core/understand.py`)
- **Input:** Raw user text + conversation history (last 3 turns)
- **Output:** `UnderstandingResult` dataclass
- **LLM call:** 1 call to qwen3:8b, temp=0.1, think=False
- **Prompt:** Focused ONLY on understanding — no tool schemas, no planning
- **Output format:** Structured JSON with:
  - `intent`: One of `conversation`, `single_tool`, `multi_step`, `clarification_needed`
  - `entities`: Extracted files, URLs, apps, search queries, dates, locations
  - `complexity`: `simple` (fast path) or `complex` (needs planner)
  - `ambiguity_score`: 0.0-1.0 (>0.6 triggers clarification question)
  - `constraints`: Implicit + explicit constraints
  - `reformulated_query`: Clean, unambiguous version of the user's request
  - `tool_hints`: Suggested tool categories (optional, from LLM's knowledge)

**Key insight:** The LLM doesn't see ANY tool schemas at this stage. It just
analyzes what the user wants. This dramatically improves accuracy because
the model isn't distracted by 41 tool definitions.

#### Stage 2: PLAN (`core/planner.py` — rewritten)
- **Input:** `UnderstandingResult` + filtered tool schemas
- **Output:** `ExecutionPlan` with validated `ToolStep` list
- **LLM call:** 1 call to qwen3:8b, temp=0.1, think=False
  - **SKIP** for `complexity == "simple"` — SemanticRouter picks the tool directly
- **Prompt:** Sees the reformulated query + ONLY relevant tool schemas (3-5 tools max, not 41)
- **Validation:** Checks that all referenced tools exist, args match schemas
- **Result forwarding:** `$PREV` / `$STEP_N` notation preserved

**Key insight:** The planner sees a clean, unambiguous query + a tiny set of
relevant tools. This is a much easier task for the LLM than V2's approach.

#### Stage 3: EXECUTE (`core/executor.py` — new)
- **Input:** `ExecutionPlan` + tool registry
- **Output:** List of `StepResult` objects
- **LLM calls:** 0 for tool execution, 1 per retry/reflect if a step fails
- **Per-step workflow:**
  1. **Act:** Call the tool with resolved arguments
  2. **Observe:** Check the result (success/failure, output size, format)
  3. **Reflect:** If failed → classify error → retry with adjusted params OR replan

**Error classification (from OpenClaw):**
| Failure Class | Recovery |
|---|---|
| `wrong_tool` | Mark tool as failed, ask planner for alternative |
| `bad_params` | Fix params based on error message, retry same tool |
| `timeout` | Retry with increased timeout |
| `unrecoverable` | Skip step, continue with remaining steps |

#### Stage 4: RESPOND (inline in orchestrator)
- **Input:** Original query + step results + understanding context
- **Output:** Streaming natural language response
- **LLM call:** 1 call to qwen3:8b, streaming, temp=0.7

---

## 4. Call Budget Analysis

| Query Type | Example | Understand | Plan | Execute | Respond | Total LLM |
|---|---|---|---|---|---|---|
| Simple chat | "How are you?" | 1 call | 0 | 0 | 0* | 1 |
| Single tool | "What's my CPU usage?" | 1 call | 0 (fast path) | 1 tool | 1 | 2 + 1 tool |
| Multi-step | "Search hackathons and save to file" | 1 call | 1 call | 2 tools | 1 | 3 + 2 tools |
| Complex | "Analyze CSV, make charts, email report" | 1 call | 1 call | 4-6 tools | 1 | 3 + N tools |
| Ambiguous | "Do that thing" | 1 call | 0 | 0 | 0** | 1 |

*Chat queries bypass plan+execute+respond — understand detects `conversation` and routes directly to brain.chat().
**Ambiguous queries return a clarification question from the understand stage.

**V2 comparison:** V2 makes 1 routing embed + 1 planning LLM call + N tool calls + 1 answer LLM call = same number of LLM calls but with WORSE prompts (all 41 schemas dumped into planning).

**V3 improvement:** Each LLM call has a focused job with minimal context, leading to higher accuracy per call despite the same call count.

---

## 5. File Structure

```
core/
 ├── understand.py      # NEW: Stage 1 — intent, entities, complexity
 ├── planner.py         # REWRITE: Stage 2 — receives UnderstandingResult
 ├── executor.py        # NEW: Stage 3 — Act/Observe/Reflect per step
 ├── orchestrator.py    # REWRITE: Thin 4-stage dispatcher
 ├── semantic_router.py # KEEP: Used by understand.py as fast-path signal
 ├── brain.py           # KEEP: LLM interface (unchanged)
 └── config.py          # KEEP: Model config (unchanged)
```

---

## 6. Performance Optimization Strategies

### 6.1 Model Quantization (30-50% faster)

| Approach | Impact | Tradeoff |
|---|---|---|
| Q4_K_M quantization | ~40% faster inference, ~30% less VRAM | Slight quality drop on edge cases |
| Q5_K_M quantization | ~25% faster, ~20% less VRAM | Negligible quality difference |
| Q8 (current, default for qwen3:8b) | Baseline | Full quality |

**Recommendation for V3:**
- Use Q4_K_M for **understand** stage (classification is robust to quantization)
- Use Q8 (current) for **plan** and **respond** stages (need higher quality)
- Can be configured per-stage in `dayzee.yaml`

**Ollama implementation:** Create custom Modelfiles:
```
# Modelfile.understand
FROM qwen3:8b-q4_k_m
PARAMETER temperature 0.1
```

### 6.2 Better Prompts (2-3x fewer retries)

The biggest performance win isn't faster models — it's **fewer LLM calls per request** through better prompts that succeed on the first try.

| Technique | Applied Where | Expected Impact |
|---|---|---|
| **Few-shot examples** in understand prompt | Stage 1 | Halves misclassification rate |
| **Constrained output** (JSON schema in prompt) | Stages 1 & 2 | Eliminates JSON parse failures |
| **Negative examples** ("do NOT do X") | Stage 2 planning | Prevents common planning errors |
| **Separated concerns** (V3 core insight) | All stages | Each prompt is 50-70% shorter than V2 |
| **Reformulated query** passed to planner | Stage 2 | Planner sees clean input, not raw ambiguity |

**Specific prompt improvements for V3:**

1. **Understand prompt:** 15-20 few-shot examples covering all intent types,
   with explicit edge cases (e.g., "visit github.com" → single_tool+URL entity,
   NOT conversation)

2. **Plan prompt:** Only 3-5 tool schemas shown (not 41), with example
   plans for 1-step, 2-step, and 3-step tasks

3. **Respond prompt:** Given structured data from executor, not raw query.
   Model doesn't need to re-interpret anything.

### 6.3 Speculative Decoding (20-40% faster)

Ollama supports speculative decoding where a smaller "draft" model proposes
tokens and the main model verifies them in batch.

| Configuration | Setup | Impact |
|---|---|---|
| Draft model: qwen3:0.6b | `ollama pull qwen3:0.6b` | 20-40% faster for qwen3:8b |
| Draft model: qwen3:1.7b | `ollama pull qwen3:1.7b` | 15-30% faster, higher acceptance |

**Implementation:**
```yaml
# dayzee.yaml
performance:
  speculative_decoding:
    enabled: true
    draft_model: "qwen3:0.6b"
    num_draft_tokens: 5
```

**Note:** Speculative decoding is most effective for high-temperature generation
(Stage 4: respond). For low-temperature JSON output (Stages 1-2), the benefit
is smaller because the draft model's predictions are less likely to match.

### 6.4 Pipeline-Level Optimizations

| Optimization | Description | Impact |
|---|---|---|
| **Fast-path for simple queries** | If understand says `conversation` or `simple`, skip plan+execute entirely | Saves 1-2 LLM calls |
| **SemanticRouter as pre-filter** | Embed query ONCE, use for both routing + tool filtering | Saves redundant embedding call |
| **Cached embeddings** | Tool embeddings cached to disk, skip re-embedding on restart | Boot time 5.5s → 0.1s |
| **Streaming understand** | Parse JSON as it streams instead of waiting for full response | Perceived latency -30% |
| **Context window management** | Cap history at 3 turns, not 10 (understand doesn't need long history) | Faster inference |

### 6.5 Hardware-Level (Windows/NVIDIA specific)

| Setting | How | Impact |
|---|---|---|
| High Performance power plan | Already set | Prevents GPU clock throttling |
| `OLLAMA_FLASH_ATTENTION=1` | Set env var | ~10% faster for long contexts |
| `OLLAMA_NUM_PARALLEL=1` | Default, keep it | No contention on single GPU |
| Dedicated VRAM budget | Close Chrome/VS Code GPU acceleration during heavy use | More VRAM for larger context |

---

## 7. Key Design Decisions

| # | Decision | OpenClaw Approach | Dayzee V3 Approach | Rationale |
|---|---|---|---|---|
| 1 | Understanding | 5 separate sub-modules | 1 focused LLM call with structured JSON output | We have 1 model, not 5 API endpoints. One well-prompted call is faster than 5 chained calls. |
| 2 | Entity extraction | Dedicated EntityExtractor class + regex validation | Combined with understand call + regex post-processing | Avoids extra LLM call. Regex catches what the LLM misses. |
| 3 | Ambiguity handling | AmbiguityDetector with confidence scoring | `ambiguity_score` field in UnderstandingResult | Same concept, no extra module. |
| 4 | Plan format | DAG with parallel branches | Sequential steps with `$PREV`/`$STEP_N` | Our executor is sync. True DAG parallelism adds complexity without benefit on 1 GPU. |
| 5 | Plan validation | Separate PlanCritic module (extra LLM call) | Inline schema validation in planner (zero LLM cost) | Check that tools exist + args match schema. Don't need LLM for this. |
| 6 | Error recovery | Full replan (rebuild DAG mid-execution) | Classify error → retry with adjusted params → skip if unrecoverable | Replan requires another expensive LLM call. Simple retry handles 90% of failures. |
| 7 | Model routing | 6+ different models for different tasks | 1 model (qwen3:8b) with different temperature/prompt per stage | Local hardware constraint. Swapping models takes 10-30s (Ollama model load). |
| 8 | Response composition | Dedicated ResponseComposer module | Inline in orchestrator (final `brain.chat()` call with step results) | Not enough complexity to warrant a separate module. |
| 9 | Memory integration | 4-tier memory (working/short/long/episodic) | Existing RAG (ChromaDB) + conversation memory | Already built, works well. |
| 10 | Observability | Structured event emission via `trace.emit()` | Loguru logging (already in place) | No distributed tracing needed for single-user local app. |

---

## 8. Implementation Plan

### Day 1: `core/understand.py` ← CURRENT
- `UnderstandingResult` dataclass
- `Understander` class with `understand(query, history) -> UnderstandingResult`
- Focused prompt with 15-20 few-shot examples
- JSON output parsing with fallback
- Integration with SemanticRouter as fast-path signal
- Unit tests for intent classification accuracy

### Day 2: Rewrite `core/planner.py`
- Accept `UnderstandingResult` instead of raw query
- Filter tools based on `tool_hints` from understand stage
- Inline plan validation (tool exists, args match schema)
- Better prompt with only 3-5 relevant tool schemas

### Day 3: Build `core/executor.py`
- `StepResult` dataclass
- `Executor.execute_plan()` with Act/Observe/Reflect per step
- Error classification and retry logic
- `$PREV`/`$STEP_N` resolution (migrated from current planner)

### Day 4: Rewrite `core/orchestrator.py`
- Thin 4-stage dispatcher:
  1. `understand()` → classification
  2. Fast-path check (conversation? simple tool?)
  3. `plan()` → execution plan
  4. `execute()` → step results
  5. `respond()` → streaming answer
- Remove old V2 dispatch logic
- Wire into `main.py`

### Day 5: Integration Testing
- End-to-end tests with real queries
- Regression tests against V2 test suite
- Performance benchmarks (latency per stage)
- Commit and update ROADMAP

---

## 9. UnderstandingResult Schema

```python
@dataclass
class UnderstandingResult:
    """Structured output from the Understand stage."""
    
    # Core classification
    intent: str          # "conversation" | "single_tool" | "multi_step" | "clarification_needed"
    complexity: str      # "simple" | "complex"
    
    # Extracted information
    entities: dict       # {"urls": [], "files": [], "apps": [], "queries": [], "dates": [], "locations": []}
    constraints: list    # ["save as PDF", "near me", "in English"]
    
    # Quality signals
    ambiguity_score: float  # 0.0 = crystal clear, 1.0 = completely ambiguous
    confidence: float       # How confident the LLM is in its classification
    
    # Processed query
    reformulated_query: str  # Clean, unambiguous version for the planner
    tool_hints: list[str]    # Suggested tool categories: ["web_search", "write_file"]
    
    # Raw data
    raw_response: str       # Full LLM response (for debugging)
```

---

## 10. Example Walkthrough

**User input:** "Search for upcoming hackathons near me and save the results to a text file"

### V2 (current — broken)
1. SemanticRouter embeds query → matches `web_search`, `browse_search`, `write_file` (correct tools)
2. Multi-step detected (conjunction "and save")
3. Planner gets ALL 41 tool schemas + raw query → struggles to produce valid plan
4. Often fails: wrong tool selection, malformed JSON, or hallucinated tool names

### V3 (proposed — fixed)
1. **Understand:** LLM sees ONLY the query (no tool schemas)
   ```json
   {
     "intent": "multi_step",
     "complexity": "complex",
     "entities": {"queries": ["upcoming hackathons near me"], "files": ["hackathons.txt"]},
     "constraints": ["save results to text file", "upcoming events", "near user location"],
     "ambiguity_score": 0.15,
     "confidence": 0.92,
     "reformulated_query": "Search the web for upcoming hackathons near the user's location, then save the search results to a text file.",
     "tool_hints": ["web_search", "write_file"]
   }
   ```

2. **Plan:** LLM sees reformulated query + ONLY `web_search` and `write_file` schemas (2 tools, not 41)
   ```json
   {
     "summary": "Search hackathons then save to file",
     "steps": [
       {"tool": "web_search", "args": {"query": "upcoming hackathons near me"}, "description": "Search for hackathons"},
       {"tool": "write_file", "args": {"path": "hackathons.txt", "content": "$PREV"}, "description": "Save results"}
     ]
   }
   ```

3. **Execute:**
   - Step 1: Act(web_search) → Observe(results returned) → Reflect(✓ success)
   - Step 2: Act(write_file with search results) → Observe(file written) → Reflect(✓ success)

4. **Respond:** LLM composes: "I found several upcoming hackathons and saved the results to hackathons.txt. Here are the highlights: ..."

---

## 11. Risk Mitigation

| Risk | Mitigation |
|---|---|
| Understand stage misclassifies → wrong pipeline | SemanticRouter as second opinion; if they disagree, use higher-confidence signal |
| Extra LLM call adds latency for simple queries | Fast-path: `conversation` and `simple` skip plan+execute entirely |
| JSON parsing failures in understand output | Same 4-level fallback as brain.py (direct → fenced → embedded → regex) |
| Planner picks wrong tools despite filtering | Inline validation + retry with wider tool set |
| Model swapping latency if using different quantizations | Use same model ID, just different prompts. Quantization variants pre-loaded. |

---

---

## 12. Programmatic Tool Calling — Script Execution Mode

### 12.1 Problem

The current V3 Execute stage (Stage 3) runs tools **sequentially with one LLM
re-sample per tool call**. For multi-step workflows this means:

- N tool calls = N round trips through the LLM
- Every intermediate result is added to conversation context (token waste)
- No conditional logic, loops, or data filtering between steps
- Latency scales linearly with step count

### 12.2 Solution — Code-as-Action

Instead of the Planner producing a JSON DAG of steps, for complex tasks the
LLM generates a **Python script** that invokes tools as async functions. A
local `ScriptRunner` executes the script in a sandboxed environment. When the
script hits an `await tool_name(args)`, execution pauses, the real tool is
called, the result is injected back, and the script continues.

**Only the script's final output** enters the conversation context. All
intermediate tool results stay inside the execution sandbox.

### 12.3 Updated Pipeline — 4-Stage with Script Branch

```
┌────────────┐     ┌──────────┐     ┌────────────────────┐     ┌──────────┐
│ UNDERSTAND │ ──► │   PLAN   │ ──► │     EXECUTE        │ ──► │ RESPOND  │
│            │     │          │     │                    │     │          │
│ Intent     │     │ Decide:  │     │ ┌── Direct Mode ──┐│     │ Compose  │
│ Entities   │     │ Direct   │     │ │ 1-2 tool calls  ││     │ natural  │
│ Complexity │     │  vs      │     │ │ (existing flow)  ││     │ response │
│ Constraints│     │ Script   │     │ └─────────────────┘│     │          │
└────────────┘     │ mode     │     │                    │     └──────────┘
                   └──────────┘     │ ┌── Script Mode ──┐│
                                    │ │ LLM generates   ││
                                    │ │ Python script   ││
                                    │ │   ↓             ││
                                    │ │ ScriptValidator ││
                                    │ │   ↓             ││
                                    │ │ ScriptRunner    ││
                                    │ │ (exec + proxy)  ││
                                    │ │   ↓             ││
                                    │ │ final output    ││
                                    │ └─────────────────┘│
                                    └────────────────────┘
```

### 12.4 Mode Selection — When Script vs Direct

| Condition | Mode | Rationale |
|---|---|---|
| `intent == "conversation"` | Chat (no tools) | No tools needed |
| `intent == "single_tool"` | Direct | One tool call, no logic needed |
| `intent == "multi_step"` AND `len(steps) <= 2` AND no conditionals | Direct | Simple enough for sequential |
| `intent == "multi_step"` AND `len(steps) >= 3` | **Script** | Enough complexity to benefit |
| Any task with loops, conditionals, or data processing | **Script** | Cannot express in JSON plan |
| Any task involving bulk/batch operations | **Script** | Loops are native in code |
| Safety-critical tools (CRITICAL tier) | Direct | Permission gate needs explicit confirmation per call |

The Planner decides the mode based on `UnderstandingResult.complexity` and
the number of `tool_hints`. If it chooses script mode, it asks the LLM to
generate a Python script instead of a JSON plan.

### 12.5 New Components

#### `core/script_runner.py` — Async Execution Engine

Responsibilities:
- Accept a Python code string from the LLM
- Inject tool proxy functions into the script's namespace
- Execute the script using `exec()` in a restricted `globals` dict
- Capture the final output (`result` variable or last expression)
- Enforce timeout (default 60s, configurable)
- Catch and report errors cleanly

```python
@dataclass
class ScriptResult:
    """Output from script execution."""
    success: bool
    output: str           # Final output — what goes into conversation context
    error: str = ""       # Error message if failed
    tool_calls: list[dict] = field(default_factory=list)  # Log of all tool calls made
    execution_time: float = 0.0
```

#### `core/tool_proxy.py` — Sandboxed Tool Callables

For each registered tool, generates a **synchronous proxy function** that:
1. Validates args against the tool's schema
2. Checks permissions via PermissionGate
3. Calls the real tool handler via ToolRegistry.execute()
4. Returns the result as a Python object (dict/str/list)
5. Logs the call (but does NOT add to conversation context)

The proxy functions are injected into the script's execution namespace:
```python
# Script sees this:
result = web_search(query="hackathons near me", num_results=5)
# Proxy intercepts → validates → calls real tool → returns result
```

Tool stubs are generated with full type signatures so the LLM knows
exactly what each function accepts and returns:
```python
def web_search(query: str, num_results: int = 5) -> list[dict]:
    """Search the web. Returns [{"title": str, "url": str, "snippet": str}, ...]"""

def write_file(path: str, content: str) -> dict:
    """Write content to a file. Returns {"success": bool, "path": str}"""

def browse_url(url: str) -> dict:
    """Navigate browser to URL. Returns {"success": bool, "title": str, "url": str}"""
```

#### `core/script_validator.py` — AST Safety Checks

Before execution, validates the script at the AST level:
- **Import whitelist:** Only `json`, `re`, `math`, `datetime`, `collections` allowed
- **Blocked builtins:** No `exec`, `eval`, `__import__`, `open`, `compile`, `globals`, `locals`
- **No subprocess/os access:** Blocks `os.system`, `subprocess`, `shutil.rmtree`, etc.
- **No network access:** All network goes through tool proxies, never `urllib`/`requests`
- **Max script length:** 200 lines (prevents runaway generation)
- **No class definitions:** Scripts should be flat procedural code

### 12.6 Script Generation Prompt

Added to the system prompt when script mode is selected:

```
When the task requires 3+ tool calls, loops, filtering, or conditionals,
write a Python script that uses the available tools as regular functions.

RULES:
1. Tools are available as regular functions (NOT async) — call them directly
2. Assign your final answer to a variable called `result`
3. Keep scripts simple and flat — no classes, no nested functions
4. Use loops and conditionals freely for data processing
5. Only import from: json, re, math, datetime, collections
6. Do NOT use: open(), exec(), eval(), os, subprocess, requests
7. Tool return values are Python objects (dicts, lists, strings)

AVAILABLE TOOL FUNCTIONS:
{tool_stubs}

EXAMPLE SCRIPT:
```python
# Task: Search for hackathons and save to file
search_results = web_search(query="upcoming hackathons 2026", num_results=10)
# Filter for relevant results
relevant = [r for r in search_results if "hackathon" in r.get("title", "").lower()]
# Format as text
lines = []
for r in relevant[:5]:
    lines.append(f"- {r['title']}: {r['url']}")
formatted = "\\n".join(lines)
# Save to file
write_file(path="hackathons.txt", content=formatted)
result = f"Found {len(relevant)} hackathons, saved top 5 to hackathons.txt"
```
```

### 12.7 Context Window Management

```
Conversation context (what the LLM sees):
  [user message]
  [script_execution_result: final `result` variable ONLY]
  [assistant: natural language response]

NOT in context:
  - The generated script itself (optional — can be excluded)
  - Intermediate tool call results
  - Script stdout/stderr (unless it IS the final output)
```

**Token savings:** A 5-tool workflow that currently adds ~5,000 tokens of
intermediate results now adds ~200 tokens of final output.

### 12.8 Error Handling

| Scenario | Recovery |
|---|---|
| Syntax error in generated code | Return error to LLM, request 1 retry |
| Tool call with bad args | Proxy returns error dict → script can handle or crash |
| Tool denied by PermissionGate | Halt script, return permission error |
| Script timeout (> 60s) | Kill execution, return timeout error |
| Runtime exception | Catch traceback, return to LLM for retry |
| Max retries (1) exhausted | Fall back to Direct mode |

### 12.9 Security Integration

- PermissionGate checks happen **inside each tool proxy call**, not at script level
- CRITICAL tier tools are **excluded from script mode** — they always go through Direct mode
  with explicit user confirmation
- Script namespace has **no access** to: filesystem (except via `file_ops` proxy),
  network (except via tool proxies), system (except via `system_info` proxy)
- Restricted builtins dict (no `__import__`, `exec`, `eval`, `open`, `compile`)

### 12.10 Tool Tier Classification for Script Mode

| Tier | Script Mode? | Rationale |
|---|---|---|
| LOW (read_file, web_search, system_info, ...) | ✅ Yes | Safe, idempotent |
| MEDIUM (write_file, run_python, clipboard, ...) | ✅ Yes | Proxy logs + audits |
| HIGH (open_app, type_text, click_at, ...) | ⚠️ Conditional | Script must pre-declare; user confirms ALL at start |
| CRITICAL (propose_edit, git_rollback, ...) | ❌ Never | Always Direct mode with PIN |

### 12.11 Model Capability Notes (7b/14b)

For smaller local models:
- Keep scripts **simple** — flat sequential code, minimal nesting
- Provide **2-3 example scripts** in the system prompt
- Tool return types must be **explicit** (typed stubs with docstrings)
- If model fails script generation twice → auto-fallback to Direct mode
- Encourage `result = ...` pattern over complex output methods

### 12.12 Files to Create/Modify

| File | Action | Purpose |
|---|---|---|
| `core/script_runner.py` | **NEW** | Script execution engine |
| `core/tool_proxy.py` | **NEW** | Generates sandboxed tool proxy functions |
| `core/script_validator.py` | **NEW** | AST-level safety checks |
| `core/orchestrator.py` | **MODIFY** | Add script-mode branch in dispatch |
| `core/brain.py` | **MODIFY** | Add `generate_script()` method with tool stubs |
| `tools/registry.py` | **MODIFY** | Add `get_tool_stubs()` for typed function signatures |
| `memory/conversation.py` | **Keep** | No change — script results excluded at orchestrator level |
| `dayzee.yaml` | **MODIFY** | Add `script_mode` config section |

### 12.13 Implementation Plan

| Day | Task |
|---|---|
| Day 1 | `core/script_validator.py` + `core/tool_proxy.py` |
| Day 2 | `core/script_runner.py` |
| Day 3 | `tools/registry.py` updates + `core/brain.py` script generation |
| Day 4 | `core/orchestrator.py` script-mode branch wiring |
| Day 5 | Integration testing + edge cases |

---

*This document is the authoritative source for V3 design decisions. Update it
as implementation progresses.*
