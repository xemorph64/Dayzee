# ============================================================
# SYSTEM CONTEXT — OpenClaw Orchestrator / ClawBot
# ============================================================
# Paste this as a Copilot system-level instruction, a
# `.github/copilot-instructions.md`, or the first message in
# a Copilot Chat workspace session.
# ============================================================

## 1. PROJECT IDENTITY

- **Name:** OpenClaw
- **Core Agent:** ClawBot
- **Purpose:** A modular, LLM-powered task-orchestration framework that receives a
  natural-language user request, autonomously decomposes it into an executable plan,
  selects or creates the tools needed, executes each step with self-correction, and
  returns a verified result — all while maintaining full observability.
- **Paradigm:** Agentic AI Orchestrator (Plan → Act → Observe → Reflect loop)
- **License:** (fill in — MIT / Apache-2.0 / proprietary)
- **Language / Runtime:** Python 3.11+ (primary), TypeScript SDK (secondary)
- **Key dependencies:** LangChain core, LangGraph, OpenAI / Anthropic / local-LLM
  adapters, Redis (state), PostgreSQL (memory), FastAPI (gateway), Celery (async
  tasks), Docker (sandboxed execution).

---

## 2. HIGH-LEVEL ARCHITECTURE

```
┌─────────────────────────────────────────────────────────────────────┐
│                        USER INTERFACE LAYER                         │
│  CLI ∙ Web UI (React) ∙ REST API ∙ WebSocket stream ∙ Slack/Discord│
└────────────────────────────┬────────────────────────────────────────┘
                             │  user_request (NL text + optional files)
                             ▼
┌─────────────────────────────────────────────────────────────────────┐
│                     API GATEWAY  (FastAPI)                           │
│  • Auth / rate-limit / session mgmt                                 │
│  • Request normalisation & schema validation                        │
│  • Streaming SSE / WS bridge                                        │
└────────────────────────────┬────────────────────────────────────────┘
                             │  NormalizedRequest
                             ▼
┌─────────────────────────────────────────────────────────────────────┐
│                                                                     │
│                     CLAWBOT  ORCHESTRATOR CORE                      │
│                                                                     │
│  ┌──────────────┐  ┌──────────────┐  ┌───────────────────────────┐  │
│  │  UNDERSTAND   │→│   PLAN       │→│  EXECUTE (Agent Loop)      │  │
│  │  (Intent +    │  │  (DAG of    │  │  ┌───────┐ ┌───────────┐  │  │
│  │   Context     │  │   sub-tasks)│  │  │ ACT   │→│ OBSERVE   │  │  │
│  │   Resolver)   │  │             │  │  └───┬───┘ └─────┬─────┘  │  │
│  └──────────────┘  └──────────────┘  │      │           │        │  │
│         ▲                             │      └───REFLECT─┘        │  │
│         │                             │       (self-correction)   │  │
│         │  context window mgmt        └───────────────────────────┘  │
│  ┌──────┴───────────────────────────────────────────────────────┐    │
│  │                 MEMORY  SUBSYSTEM                            │    │
│  │  Short-term (Redis) ∙ Long-term (pgvector) ∙ Episodic logs  │    │
│  └──────────────────────────────────────────────────────────────┘    │
│                                                                     │
│  ┌──────────────────────────────────────────────────────────────┐    │
│  │                 TOOL  REGISTRY                               │    │
│  │  Built-in tools ∙ MCP servers ∙ Dynamic tool-gen ∙ Sandbox   │    │
│  └──────────────────────────────────────────────────────────────┘    │
│                                                                     │
│  ┌──────────────────────────────────────────────────────────────┐    │
│  │                 MODEL  ROUTER                                │    │
│  │  GPT-4o ∙ Claude 3.5 ∙ Llama-3 ∙ Mistral ∙ cost/latency    │    │
│  │  optimiser ∙ fallback chain                                  │    │
│  └──────────────────────────────────────────────────────────────┘    │
│                                                                     │
└────────────────────────────┬────────────────────────────────────────┘
                             │  ExecutionResult
                             ▼
┌─────────────────────────────────────────────────────────────────────┐
│                   RESPONSE  COMPOSER                                │
│  • Formats answer (markdown, code, file, chart…)                    │
│  • Cites sources / tool outputs                                     │
│  • Confidence / uncertainty flag                                    │
│  • Streams back through gateway                                     │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 3. CORE MODULES — DETAILED BREAKDOWN

### 3.1  `understand` — Intent & Context Resolver

**Location:** `openclaw/core/understand/`

**Responsibility:** Transform the raw user message into a structured, unambiguous
internal representation before any planning begins.

**Sub-components:**

| Component | File | What it does |
|---|---|---|
| `IntentClassifier` | `intent.py` | Few-shot LLM call that maps the request to one of N canonical intent types (`code_generation`, `research`, `data_analysis`, `file_manipulation`, `conversation`, `multi_step_workflow`, `clarification_needed`). Returns confidence score. |
| `EntityExtractor` | `entities.py` | Pulls structured entities: languages, frameworks, file paths, URLs, dates, quantities, personas. Uses a combination of regex pre-pass + LLM extraction. |
| `AmbiguityDetector` | `ambiguity.py` | Scores request clarity 0-1. If < threshold (default 0.6), triggers a **clarifying question** back to the user instead of proceeding. Prevents wasted compute on vague prompts. |
| `ContextAssembler` | `context.py` | Gathers all relevant context: (a) conversation history from short-term memory, (b) relevant long-term memories via vector similarity search, (c) repo/file context if applicable (tree-sitter AST, git diff), (d) user profile/preferences. Packs into a `ContextEnvelope`. |
| `ConstraintParser` | `constraints.py` | Extracts explicit/implicit constraints: "must use Python 3.12", "no external APIs", "under 200 lines", "budget $0.05". Attaches as hard/soft constraint objects. |

**Output:** `UnderstandingResult(intent, entities, context_envelope, constraints, confidence)`

**Key design decision:** Understanding happens *before* the planner sees anything.
This prevents the planner from hallucinating structure around a misunderstood request.

---

### 3.2  `plan` — Task Decomposition & DAG Builder

**Location:** `openclaw/core/plan/`

**Responsibility:** Convert the `UnderstandingResult` into a **directed acyclic graph
(DAG)** of concrete sub-tasks, each annotated with the tool(s) it needs.

**Algorithm (hybrid):**

```
1.  SYSTEM receives UnderstandingResult
2.  IF intent == simple (single-tool, high confidence):
        → Create single-node DAG (fast path)
3.  ELSE:
        a. LLM generates a chain-of-thought decomposition
           (prompt includes: intent, entities, constraints,
            available tools manifest, previous similar plans
            retrieved from episodic memory)
        b. Output is parsed into TaskNode objects:
             TaskNode {
               id: str
               description: str
               tool_hint: str | None
               depends_on: list[str]   # edges in the DAG
               estimated_tokens: int
               retry_policy: RetryPolicy
             }
        c. DAG is validated:
             - No cycles (topological sort)
             - All tool_hints resolve to registered tools
             - Estimated total cost ≤ budget constraint
             - Parallelisable branches identified
        d. If validation fails → re-prompt LLM with error feedback (max 2 retries)
4.  DAG is frozen and emitted as `ExecutionPlan`
```

**Output:** `ExecutionPlan(dag: DAG[TaskNode], metadata, estimated_cost, estimated_time)`

**Optimisation hooks:**
- `PlanCache`: If a structurally similar plan was executed recently and succeeded,
  reuse it (cosine similarity on plan embeddings > 0.92).
- `PlanCritic`: A second, cheaper LLM call reviews the plan for logical errors
  before execution (optional, toggled by `OPENCLAW_PLAN_REVIEW=true`).

---

### 3.3  `execute` — The Agent Loop (Act → Observe → Reflect)

**Location:** `openclaw/core/execute/`

This is the heart of ClawBot.  It implements a **LangGraph state machine** that
processes each `TaskNode` in topological order (with parallel fan-out where the DAG
allows).

#### State Machine

```
                     ┌──────────────────┐
                     │   TASK_READY     │
                     └────────┬─────────┘
                              │
                     ┌────────▼─────────┐
             ┌───────│   SELECT_TOOL    │
             │       └────────┬─────────┘
             │                │ tool selected
             │       ┌────────▼─────────┐
             │       │   ACT            │──── call tool / LLM / code executor
             │       └────────┬─────────┘
             │                │ raw output
             │       ┌────────▼─────────┐
             │       │   OBSERVE        │──── parse output, check for errors
             │       └────────┬─────────┘
             │                │
             │       ┌────────▼─────────┐
             │  ┌────│   REFLECT        │──── did it satisfy the sub-task?
             │  │    └────────┬─────────┘
             │  │             │ yes ──────────► TASK_COMPLETE
             │  │ no (retry)  │
             │  └─────────────┘
             │
             │ no tool found
             ▼
     ┌───────────────┐
     │ DYNAMIC_TOOL  │──── generate tool on-the-fly (code-gen + sandbox test)
     │ _GENERATION   │
     └───────┬───────┘
             │ tool ready → back to ACT
             └──────────────────────────────►
```

#### 3.3.1  SELECT_TOOL

```python
# Pseudo-code
def select_tool(task_node, tool_registry, context):
    # 1. If task_node.tool_hint exists and is valid → use it
    # 2. Else: semantic search over tool_registry descriptions
    #    using task_node.description as query
    # 3. Rank by: relevance_score * reliability_score * cost_efficiency
    # 4. If top score < threshold → enter DYNAMIC_TOOL_GENERATION
    # 5. Return SelectedTool with bound parameters
```

#### 3.3.2  ACT

- Invokes the selected tool inside a **sandboxed Docker container** (for code
  execution, shell commands, file I/O) or via API call (for web search, database
  queries, MCP server calls).
- Timeout: per-tool configurable, default 120s.
- Token budget: each ACT step has a max token envelope; if the tool is an LLM
  call, the prompt is compressed/truncated to fit.
- All inputs/outputs are logged to the `ExecutionTrace`.

#### 3.3.3  OBSERVE

- Parses raw tool output into structured form.
- Checks for:
  - Runtime errors / exceptions
  - Empty or malformed output
  - Output that violates constraints (e.g., generated code uses a banned library)
- Attaches `ObservationResult(status, parsed_output, issues[])`.

#### 3.3.4  REFLECT

- An LLM call (can be a cheaper/faster model) that receives:
  - The sub-task description
  - The action taken
  - The observation
  - The constraints
- It answers three questions:
  1. **Did this action satisfy the sub-task?** (yes / partial / no)
  2. **If not, what went wrong?** (classification: wrong_tool, bad_params,
     incomplete_output, hallucination, timeout, external_failure)
  3. **What should the next action be?** (retry_same, retry_different_tool,
     modify_params, escalate_to_user, abort)
- **Self-correction budget:** Each task node gets `max_retries` (default 3).
  After exhaustion → mark as FAILED, trigger the planner's `replan` hook which
  can restructure downstream tasks.

#### 3.3.5  DYNAMIC TOOL GENERATION

When no existing tool matches:
1. ClawBot writes a Python function (tool stub) with docstring + type hints.
2. Generates unit tests for it.
3. Executes tests in sandbox.
4. If tests pass → registers the tool in the `ToolRegistry` (ephemeral by
   default; can be promoted to persistent with user approval).
5. Returns to ACT with the new tool.

---

### 3.4  `memory` — Multi-Tier Memory System

| Tier | Store | TTL | What's stored |
|---|---|---|---|
| **Working Memory** | In-process dict | Request lifetime | Current plan, intermediate results, scratchpad |
| **Short-term Memory** | Redis | Session (configurable, default 24h) | Conversation turns, recent tool outputs, user corrections |
| **Long-term Memory** | PostgreSQL + pgvector | Indefinite | Embeddings of past plans, successful tool chains, user preferences, learned facts |
| **Episodic Memory** | PostgreSQL (structured) | Indefinite | Full execution traces (plan → actions → observations → reflections → outcome). Used for few-shot retrieval and self-improvement |

**Retrieval strategy for context assembly:**
```
query = embed(current_request)
candidates = vector_search(long_term_store, query, top_k=10)
reranked = cross_encoder_rerank(candidates, current_request, top_k=3)
return reranked
```

---

### 3.5  `tools` — Tool Registry & MCP Integration

**Location:** `openclaw/tools/`

```
tools/
├── builtin/
│   ├── code_executor.py      # Run Python/JS/Shell in sandbox
│   ├── web_search.py          # Bing/Google/Tavily
│   ├── web_scraper.py         # Playwright-based
│   ├── file_manager.py        # Read/write/diff files
│   ├── database_query.py      # SQL/NoSQL with schema introspection
│   ├── api_caller.py          # Generic HTTP with auth
│   ├── math_engine.py         # SymPy / NumPy computations
│   ├── image_gen.py           # DALL-E / Stable Diffusion
│   └── ...
├── mcp/
│   ├── mcp_client.py          # Model Context Protocol client
│   ├── server_registry.json   # Known MCP servers
│   └── ...
├── dynamic/
│   ├── generator.py           # On-the-fly tool creation
│   ├── sandbox.py             # Docker sandbox manager
│   └── test_runner.py         # Auto-test generated tools
└── registry.py                # Central ToolRegistry class
```

**Tool interface contract:**
```python
class Tool(ABC):
    name: str
    description: str           # Used for semantic matching
    parameters: JSONSchema     # Strict schema for LLM function-calling
    requires_sandbox: bool
    cost_estimate: CostModel   # tokens / API calls / compute time
    
    @abstractmethod
    async def execute(self, params: dict, context: ContextEnvelope) -> ToolResult:
        ...
    
    def validate_output(self, result: ToolResult) -> ValidationResult:
        ...
```

---

### 3.6  `model_router` — Multi-Model Intelligence

**Location:** `openclaw/core/model_router/`

Not every LLM call needs GPT-4o.  The router selects the optimal model per call:

| Call type | Default model | Why |
|---|---|---|
| Intent classification | `gpt-4o-mini` / `claude-3-haiku` | Fast, cheap, high accuracy for classification |
| Plan generation | `gpt-4o` / `claude-3.5-sonnet` | Needs strong reasoning |
| Code generation | `claude-3.5-sonnet` / `gpt-4o` | Best code benchmarks |
| Reflection / self-check | `gpt-4o-mini` | Cheaper, still sufficient for yes/no + error classification |
| Embedding | `text-embedding-3-small` | Cost-effective for retrieval |
| Summarisation / compression | `gpt-4o-mini` | Bulk processing |

**Fallback chain:** If primary model fails (rate limit, outage), automatically
retry with next model in the chain.  Configurable in `model_config.yaml`.

**Cost governor:** Tracks cumulative spend per request.  If approaching budget
constraint, switches to cheaper models or asks user for approval to continue.

---

## 4. END-TO-END WORKFLOW — HOW CLAWBOT COMPLETES A USER REQUEST

Here is the exact sequence for a non-trivial request like:
> *"Analyse this CSV of sales data, find the top 5 products by revenue per region,
>   generate a bar chart for each region, and email me the report as a PDF."*

```
STEP  COMPONENT           ACTION
────  ──────────────────  ──────────────────────────────────────────────────
 1    API Gateway         Receives request, authenticates user, creates
                          session_id, normalises input.

 2    IntentClassifier    Classifies as `multi_step_workflow` (confidence 0.94).

 3    EntityExtractor     Extracts: {file: "sales.csv", metric: "revenue",
                          grouping: ["product", "region"], top_k: 5,
                          output: ["bar_chart", "pdf", "email"],
                          recipient: user.email}.

 4    AmbiguityDetector   Score 0.82 → clear enough, proceed.

 5    ContextAssembler    Retrieves: user's previous data-analysis requests
                          (episodic), user's chart style preferences (long-term),
                          the uploaded CSV file reference.

 6    ConstraintParser    Implicit constraints: output must be PDF, must email,
                          no explicit budget → use default ($0.50).

 7    Planner (LLM)       Generates DAG:
                          
                          T1: Load & validate CSV          [file_manager]
                              │
                          T2: Compute revenue per product  [code_executor]
                              per region
                              │
                          T3: Rank top 5 per region        [code_executor]
                              │
                          ┌───┴───┐
                          T4a-N:  Generate bar chart       [code_executor +
                          (one per region, parallel)        matplotlib]
                          └───┬───┘
                              │
                          T5: Compose report (markdown)    [LLM]
                              │
                          T6: Render to PDF                [code_executor +
                              │                             weasyprint]
                          T7: Email PDF to user            [api_caller / SMTP]

 8    PlanCritic          Reviews DAG → approves (no logical issues).

 9    Executor: T1        SELECT_TOOL → file_manager.read_csv
                          ACT → reads CSV, returns DataFrame schema + head
                          OBSERVE → 12 columns, 45k rows, no nulls in revenue
                          REFLECT → ✓ success

10    Executor: T2        SELECT_TOOL → code_executor
                          ACT → runs pandas groupby + sum
                          OBSERVE → returns dict[region → list[(product, rev)]]
                          REFLECT → ✓ success

11    Executor: T3        ACT → sorts + slices top 5 per region
                          REFLECT → ✓ success

12    Executor: T4a-T4d   Fan-out: 4 regions in parallel
          (parallel)      Each: ACT → matplotlib bar chart → saved as PNG
                          REFLECT → ✓ all succeed

13    Executor: T5        ACT → LLM composes markdown report with chart refs
                          REFLECT → ✓ looks good

14    Executor: T6        ACT → weasyprint renders markdown+PNGs → PDF
                          OBSERVE → PDF is 4 pages, 1.2 MB
                          REFLECT → ✓ success

15    Executor: T7        ACT → sends email via SMTP with PDF attachment
                          OBSERVE → SMTP 250 OK
                          REFLECT → ✓ delivered

16    Response Composer    Formats final user-facing message:
                          "✅ Done! I analysed 45,000 rows across 4 regions.
                           Top 5 products per region identified. Report with
                           charts emailed to you@example.com.
                           [View PDF] [View execution trace]"

17    Memory Write        - Episodic: full trace saved
                          - Long-term: plan embedding saved for future reuse
                          - Short-term: conversation updated

18    API Gateway         Streams response back to user via SSE/WebSocket.
```

---

## 5. HOW CLAWBOT "UNDERSTANDS" — DEEP DIVE

Understanding is NOT a single LLM call.  It is a **pipeline of 5 stages** that
progressively enriches the internal representation:

```
Raw text
  │
  ├─► [1] PRE-PROCESSING
  │       • Language detection
  │       • Typo correction (optional)
  │       • Reference resolution ("that file" → last mentioned file)
  │       • Code block extraction & language detection
  │
  ├─► [2] INTENT CLASSIFICATION (LLM, few-shot)
  │       • Returns: primary_intent, secondary_intents[], confidence
  │       • Prompt includes 15-20 curated few-shot examples per intent type
  │       • Low confidence → ask user to clarify
  │
  ├─► [3] ENTITY EXTRACTION (LLM + regex)
  │       • Structured output (JSON mode / function calling)
  │       • Validated against known schemas
  │       • Unknown entities flagged for planner attention
  │
  ├─► [4] CONTEXT ENRICHMENT
  │       • Vector search over long-term memory
  │       • File/repo context via tree-sitter (if code-related)
  │       • Web search for current information (if request implies recency)
  │       • User preference overlay
  │
  └─► [5] CONSTRAINT SYNTHESIS
          • Merges explicit constraints from user message
            with implicit constraints from user profile,
            system defaults, and safety policies.
          • Outputs ranked constraint list with hard/soft classification.
```

The result is a rich `UnderstandingResult` that the planner can work with
**without needing to re-interpret the original natural language**.

---

## 6. SELF-CORRECTION & ERROR RECOVERY

ClawBot does NOT just retry blindly.  The Reflect stage classifies failures:

| Failure class | Recovery strategy |
|---|---|
| `wrong_tool` | Re-enter SELECT_TOOL with negative signal for the failed tool |
| `bad_params` | Adjust parameters based on error message, retry same tool |
| `incomplete_output` | Ask tool for continuation / increase token limit |
| `hallucination` | Validate output against ground truth (if available), re-prompt with stricter instructions |
| `timeout` | Increase timeout or switch to faster tool/model |
| `external_failure` | Retry with exponential backoff, then failover to alternative service |
| `budget_exceeded` | Switch to cheaper model, reduce scope, or ask user |
| `unrecoverable` | Mark task FAILED, trigger `replan` to restructure remaining DAG |

**Replan hook:** When a task fails irrecoverably, the planner receives the
partial execution state and generates an alternative path. Example: if email
sending fails, offer to save the PDF to cloud storage and share a link instead.

---

## 7. SAFETY & GUARDRAILS

| Layer | Mechanism |
|---|---|
| Input | Content filter, prompt injection detection, PII scanner |
| Planning | Constraint validator rejects plans that violate policies |
| Execution | All code runs in Docker sandbox with no network (unless explicitly allowed), resource limits (CPU, RAM, time), filesystem isolation |
| Output | Output scanner for PII leakage, harmful content, hallucination markers |
| Human-in-the-loop | Configurable approval gates for destructive actions (delete, send, publish) |

---

## 8. CONFIGURATION & EXTENSION POINTS

```yaml
# openclaw.config.yaml
orchestrator:
  max_plan_retries: 2
  max_task_retries: 3
  default_budget_usd: 0.50
  plan_review_enabled: true
  parallel_execution: true
  max_parallel_tasks: 4

models:
  planning: "claude-3.5-sonnet"
  coding: "claude-3.5-sonnet"
  reflection: "gpt-4o-mini"
  embedding: "text-embedding-3-small"
  fallback_chain: ["gpt-4o", "claude-3.5-sonnet", "llama-3-70b"]

memory:
  short_term_ttl: 86400
  long_term_similarity_threshold: 0.78
  episodic_retention_days: 90

sandbox:
  docker_image: "openclaw/sandbox:latest"
  timeout_seconds: 120
  max_memory_mb: 512
  network_access: false

safety:
  prompt_injection_detection: true
  pii_scanning: true
  approval_required_for: ["email", "delete", "publish", "payment"]
```

**Adding a custom tool:**
```python
from openclaw.tools import Tool, ToolResult

class MyCustomTool(Tool):
    name = "my_custom_tool"
    description = "Does X given Y and Z"
    parameters = {
        "type": "object",
        "properties": {
            "input_data": {"type": "string", "description": "..."},
        },
        "required": ["input_data"]
    }
    requires_sandbox = False
    
    async def execute(self, params, context):
        result = do_something(params["input_data"])
        return ToolResult(success=True, data=result)

# Auto-registered via entry_points or explicit:
# tool_registry.register(MyCustomTool())
```

---

## 9. DIRECTORY STRUCTURE

```
openclaw/
├── core/
│   ├── understand/
│   │   ├── intent.py
│   │   ├── entities.py
│   │   ├── ambiguity.py
│   │   ├── context.py
│   │   └── constraints.py
│   ├── plan/
│   │   ├── planner.py
│   │   ├── dag.py
│   │   ├── task_node.py
│   │   ├── plan_cache.py
│   │   └── plan_critic.py
│   ├── execute/
│   │   ├── executor.py         # LangGraph state machine
│   │   ├── act.py
│   │   ├── observe.py
│   │   ├── reflect.py
│   │   └── replan.py
│   ├── memory/
│   │   ├── working.py
│   │   ├── short_term.py
│   │   ├── long_term.py
│   │   └── episodic.py
│   ├── model_router/
│   │   ├── router.py
│   │   ├── cost_governor.py
│   │   └── fallback.py
│   └── response/
│       ├── composer.py
│       └── formatter.py
├── tools/
│   ├── builtin/  (see section 3.5)
│   ├── mcp/
│   ├── dynamic/
│   └── registry.py
├── gateway/
│   ├── app.py                  # FastAPI
│   ├── auth.py
│   ├── streaming.py
│   └── middleware.py
├── safety/
│   ├── input_filter.py
│   ├── output_filter.py
│   ├── sandbox_manager.py
│   └── approval_gate.py
├── config/
│   ├── openclaw.config.yaml
│   └── model_config.yaml
├── tests/
├── docs/
└── pyproject.toml
```

---

## 10. KEY DESIGN PRINCIPLES FOR COPILOT TO FOLLOW

When generating or modifying code in this project, adhere to:

1. **Separation of concerns:** Understanding, Planning, and Execution are
   strictly decoupled.  Never mix intent parsing logic into the executor.
2. **Every tool is a first-class citizen** with schema, validation, and cost model.
3. **Observability everywhere:** Every state transition emits a structured log
   event.  Use `openclaw.trace.emit()`.
4. **Fail gracefully, recover smartly:** Always classify errors before retrying.
   Never blindly retry the same action.
5. **Budget-awareness:** Every LLM call and tool invocation tracks token/cost.
   Respect `cost_governor` limits.
6. **Type safety:** All inter-module data passes through Pydantic models.
   No raw dicts across module boundaries.
7. **Async-first:** All I/O-bound operations are `async`.  Use `asyncio`
   and `aiohttp`/`httpx`.
8. **Test coverage:** Every tool, every planner prompt, every reflect heuristic
   has unit tests.  Use `pytest` + `pytest-asyncio`.
9. **Security by default:** Sandbox untrusted execution.  Scan inputs/outputs.
   Require approval for destructive actions.
10. **Model-agnostic:** Never hard-code model names in business logic.  Always
    go through `model_router`.

---

## 11. GLOSSARY

| Term | Meaning |
|---|---|
| **ClawBot** | The agent persona — the user-facing identity of the orchestrator |
| **OpenClaw** | The framework / platform name |
| **ContextEnvelope** | Bundled context object passed through the pipeline |
| **ExecutionPlan** | Frozen DAG of TaskNodes ready for execution |
| **TaskNode** | Single unit of work in the plan DAG |
| **ToolResult** | Structured output from any tool execution |
| **ExecutionTrace** | Complete log of a request's lifecycle (for debugging & learning) |
| **Reflect** | The self-evaluation step after each action |
| **Replan** | Mid-execution plan modification triggered by unrecoverable failure |
| **MCP** | Model Context Protocol — standard for tool/server interop |
| **Cost Governor** | Module that enforces spending limits per request |

---

# END OF SYSTEM CONTEXT
# Copilot: Use everything above as your ground truth for this project.
# When in doubt, refer to the architecture diagram and workflow sequence.