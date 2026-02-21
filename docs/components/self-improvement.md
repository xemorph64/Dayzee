# Component: Self-Improvement Engine

> *Dayzee can understand its own code, measure its own performance, and propose improvements to itself — with your oversight at every step.*

---

## Overview

The self-improvement engine is what separates Dayzee from a static assistant. Over time, through your use and feedback, it becomes calibrated to how *you* think and work — not just how an average user does.

**Core principle:** Dayzee proposes. You approve. No surprises.

---

## Self-Improvement Levels

| Level | What It Does | Autonomy |
|-------|-------------|---------|
| **L1: Self-Awareness** | Track success/failure rates, maintain self-model document | Fully automatic |
| **L2: Self-Tuning** | Adjust temperature, reorder tool preferences, update user preference model | Fully automatic |
| **L3: Self-Expanding** | Write new tool definitions, create workflow templates, add to knowledge base | Propose → you approve |
| **L4: Self-Modifying** | Write new code, modify system prompts, patch existing tools | Propose + Tier 3 gate |
| **L5: Self-Evolving** | Trigger fine-tuning runs, swap models based on benchmarks | Supervised only — you initiate |

---

## The Self-Model Document

A living markdown/YAML file Dayzee continuously maintains about itself. Also ingested as part of its semantic memory — Dayzee can query its own self-model.

```yaml
# self-model.yaml — maintained by Dayzee, readable by Dayzee

strengths:
  - capability: "Code generation"
    success_rate: 0.87
    sample_count: 120
  - capability: "File operations"
    success_rate: 0.93
    sample_count: 85

weaknesses:
  - capability: "Multi-step calendar operations"
    success_rate: 0.61
    sample_count: 28
    known_issue: "Fails when recurring events span timezones"

user_preferences:
  response_style: "Concise, direct"
  code_language_preference: "Python over shell"
  comment_density: "Always include docstrings"
  verbosity_level: 3  # 1-5 scale

current_config:
  orchestrator: "qwen2.5:1.5b"
  reasoner: "qwen2.5:14b-q4_K_M"
  coder: "qwen2.5-coder:7b-q8"
  chat: "qwen2.5:7b-q4_K_M"
  reasoning_temperature: 0.3
  chat_temperature: 0.7

improvement_log:
  - date: "2026-02-28"
    type: "prompt_edit"
    description: "Adjusted code specialist system prompt"
    before_success_rate: 0.72
    after_success_rate: 0.85
    approved_by: "user"
    commit: "abc123f"
```

---

## The Reflection Cycle

Runs periodically — after every 50 interactions, or on a nightly schedule.

```
Recent interaction logs (last N sessions)
    ↓
Reasoner analyzes: "What task types am I failing? What patterns exist in errors?
                    What does the user seem to prefer that I'm not doing?
                    Are there repeated tasks I should automate better?"
    ↓
Generate improvement plan (structured output)
    ↓
Categorize each proposal:
    ├── AUTO      → Apply immediately (parameter tuning, preference updates)
    ├── PROPOSE   → Queue for user review (prompts, new tools, config)
    └── SUPERVISED → Log for later (fine-tuning, security, core logic)
    ↓
Apply auto changes + notify
Present proposals to user in review UI
```

---

## Feedback Collection

### Explicit Signals
Every response surfaces lightweight feedback options:
- **👍 Good** — positive training example stored
- **👎 Bad** — Dayzee asks "What should I have done differently?" → labeled correction stored
- **✏️ Edit** — user edits the response; diff stored as correction signal
- **🔄 Redo** — Dayzee generates a new response; original flagged as negative

### Implicit Signals

| Observation | Signal |
|------------|--------|
| User accepted action without changes | Positive |
| User said "thanks / perfect / exactly" | Positive |
| Task completed without errors | Positive |
| User rephrased the same request | Negative |
| Tool execution threw an error | Negative |
| User said "no / wrong / not that" | Negative |
| User abandoned conversation mid-task | Weak negative |

### Training Data Pipeline
Accumulated over months of use:
1. Explicit 👍 pairs → `(input, good_response)` examples
2. Explicit ✏️ corrections → `(input, bad_response, corrected_response)` examples
3. Comparative pairs → `(input, chosen, rejected)` for DPO training
4. User preference profile → personality/style fine-tuning signal

When ~500 quality examples are accumulated → trigger QLoRA fine-tuning run (see [ROADMAP.md](../ROADMAP.md) Phase 6).

---

## Self-Modification Toolchain

### How a Self-Modification Works (Step by Step)

1. Dayzee identifies a proposed change (from reflection cycle or explicit request like "make your code responses shorter")
2. Uses the Code Specialist to generate a diff against the relevant file
3. Presents the diff, the reasoning, and the expected impact to you
4. **Tier 3 gate fires** — requires PIN or TOTP authentication
5. On approval:
   - Backup the original file
   - Apply the diff
   - Run the test suite (if it fails, reject and alert)
   - Git commit with AI-written message: `self-improve(code-specialist): reduce verbosity in code explanations`
   - Re-index the modified file in ChromaDB
   - Log the change in `self-model.yaml` improvement_log

### What Dayzee Can Modify

| Target | Examples | Gate |
|--------|---------|------|
| System prompts | Tone, verbosity, persona rules | Tier 3 + propose |
| Tool implementations | Bug fixes, better error handling, new parameters | Tier 3 + propose |
| New tool definitions | Entirely new capabilities | Tier 3 + propose |
| Router rules | What routes to which specialist | Tier 3 + propose |
| Memory retrieval logic | How much context, what to include | Tier 3 + propose |
| Config values | Temperature, keep-alive times | Auto (low-risk) |
| User preference model | How it thinks you like responses | Auto |
| `security.py` / tier gates | ❌ NEVER | Hardcoded read-only |
| The safety rules themselves | ❌ NEVER | Hardcoded read-only |

---

## Prompt Evolution & A/B Testing

System prompts are versioned and treated as artifacts with measurable performance.

- Each task type (code, reasoning, chat, device) has an active prompt + performance metrics
- When success rate for a task type drops below threshold (e.g., < 75%), Dayzee generates a variation
- Variation: 30% traffic | Active: 70% traffic
- After N samples, declare winner automatically or escalate to human choice
- All prompt versions stored in `configs/prompts/history/` — fully auditable

---

## Safety Architecture

### Immutable Core
The following files are **read-only to the agent** — enforced at the filesystem level (restricted user account) AND in code:

```
security/auth.py
security/permissions.py        ← tier gate logic lives here
security/safety_rules.py       ← these rules, hardcoded
```

Dayzee cannot modify these files under any instruction, prompt, or authentication level. Period.

### Test Suite Gating
Before any self-modification goes live:
- Run full test suite (`tests/`)
- Any test failure → reject change, alert user, log the failure
- Test suite itself can only be modified by you (Tier 3 + developer flag)

### Gradual Trust Model

| Timeframe | Auto-approval scope |
|-----------|-------------------|
| Phase 4 first month | Nothing — all proposals require review |
| After 1 month of clean track record | Low-risk parameter changes auto-approved |
| After 3 months | Prompt edits auto-approved if test suite passes |
| Never | Security module changes |

### Rollback
```
"Dayzee, undo the last change"     → Tier 2 confirmation → git revert
"Dayzee, restore to last week"     → Tier 2 confirmation → git checkout <date>
"Dayzee, show me all your recent changes"  → git log --oneline (filtered to self-improvement commits)
```

---

## Code Self-Awareness: RAG Over Own Source

Dayzee's source code is indexed in ChromaDB alongside all other knowledge. This means Dayzee can answer:
- "Why do you handle OAuth the way you do?"
- "What tools do you have for file operations?"
- "Which file would I need to edit to add a new specialist?"
- "Read your own orchestrator.py and explain what happens when I ask you to delete a file"

This self-indexing runs automatically whenever a file is modified (either by you or by a self-modification), keeping the vector store in sync.

---

*Component status: 🟡 Designed — implementation in Phase 4*
*See [session-02-self-improvement.md](../brainstorming/session-02-self-improvement.md) for ideation notes*
*Last updated: February 2026*
