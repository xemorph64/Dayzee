# Session 02: Self-Improvement Architecture + Knowledge Organization

**Date:** February 21, 2026
**Topic:** How does Dayzee understand and improve itself? How do we organize all this knowledge?
**Status:** 🟢 Decided (architecture), 🟡 Ideation (implementation details)

---

## Context

Following Session 01's hardware reality check and architecture decisions, Session 02 focused on two questions:
1. What does "self-improving AI" actually mean in practice, and how do you build it safely?
2. How do we store and organize all this brainstorming so it stays useful?

---

## Key Ideas Explored

### Self-Improvement Is a Spectrum

Not all self-improvement is the same:

| Level | What It Means | Safety | Status |
|-------|--------------|--------|--------|
| **L1: Self-Awareness** | Track success/failure, maintain a self-model document | Very safe | ✅ Build first |
| **L2: Self-Tuning** | Adjust temperature, re-order tool preferences based on outcomes | Safe | ✅ Build first |
| **L3: Self-Expanding** | Learn new tools, create workflow templates | Moderate | ✅ Phase 4 |
| **L4: Self-Modifying** | Write new tool handlers, modify own code | Requires gates | ✅ Phase 4 (Tier 3 gated) |
| **L5: Self-Evolving** | Choose own models, trigger fine-tuning runs | Requires strong guardrails | 🟡 Phase 6 |

**Key principle:** Dayzee can PROPOSE changes to itself. YOU approve them. Over time, you grant more autonomy for low-risk modifications.

### The Reflection Loop

Periodically (after every N interactions, or nightly), Dayzee:
1. Gathers recent interaction logs (task type, success rate, user feedback, errors)
2. Runs the Reasoner against this data: "What patterns do you see? Where am I failing? What should change?"
3. Generates an **improvement plan** with categorized proposals:
   - **Auto-apply:** safe changes (parameter adjustments, preference updates, self-model document updates)
   - **Propose for approval:** prompt edits, new tool definitions, config changes
   - **Supervised only:** fine-tuning runs, security policy changes, core logic changes
4. Presents proposals in a clean review interface; you accept or reject each

### Feedback Collection

**Explicit feedback:**
- 👍 / 👎 / ✏️ / 🔄 on every response
- On 👎 or ✏️: Dayzee asks "What should I have done differently?" → stored as labeled training example
- Periodic check-ins: "I've been doing X for Y tasks — is that working for you?"

**Implicit feedback signals:**
- User accepted action without edits → positive signal
- User rephrased the same request → negative signal
- User said "thanks / perfect / great" → positive signal
- Tool execution errored → negative signal
- User abandoned conversation abruptly → weak negative signal

These signals feed into the fine-tuning training set (see Phase 6 in [ROADMAP.md](../ROADMAP.md)).

### Prompt Evolution

System prompts are versioned and A/B tested:
- Each task type has a prompt with a tracked success rate
- When success rate falls below threshold, Dayzee generates a variation
- Variation is served to 30% of relevant requests
- After N samples, declare winner or escalate to human review

### The Self-Model Document

A living markdown file Dayzee maintains about itself:
```yaml
strengths:
  - "Good at code generation (87% success rate over last 50 tasks)"
  - "Fast at file operations"
weaknesses:
  - "Struggles with multi-step calendar operations"
  - "Sometimes over-explains simple answers"
user_preferences:
  - "User prefers concise answers"
  - "User wants code comments"
  - "User prefers Python over shell scripts"
current_config:
  model: qwen2.5:14b-q4_K_M (reasoner)
  reasoning_temp: 0.3
  chat_temp: 0.7
improvement_log:
  - date: 2026-02-15
    change: "Adjusted code response prompt"
    impact: "Success rate improved 72% → 85%"
```

This document is a first-class part of Dayzee's context — it reads its own self-model before certain decisions.

### Safety Rails Are Non-Negotiable

The five rules for self-modification that cannot be overridden:

1. **Version everything** — every change is git-committed before going live; one-click rollback
2. **Sandbox first** — new tools tested in isolation, new prompts evaluated against test suite
3. **Immutable core** — `security.py`, tier gate logic, and the safety rules themselves are read-only files; Dayzee has no permission to modify them
4. **Gradual trust** — start fully supervised; slowly allow auto-approval of low-risk changes as track record builds
5. **Observable** — dashboard showing all self-modifications with before/after metrics

### The Documentation-as-Configuration Insight

A realization from this session: the docs folder IS Dayzee's knowledge base.

```
You write design decisions
    → Dayzee indexes them (same ChromaDB as everything else)
    → Dayzee reads its own design and follows it
    → Dayzee proposes updates to docs when architecture evolves
    → You review and approve doc changes
    → Documentation stays in sync with reality automatically
```

This creates a virtuous loop: good documentation makes a better agent, and a good agent maintains better documentation.

---

## Architecture Additions to Session 01

Session 02 adds these components to the architecture:

| Component | Purpose | Phase |
|-----------|---------|-------|
| Self-model document | Living self-description, strengths/weaknesses | Phase 4 |
| Performance tracker | Logs outcome of every interaction | Phase 4 |
| Reflection cycle | Periodic performance review + proposal generation | Phase 4 |
| Prompt versioning + A/B testing | Evolve system prompts based on outcomes | Phase 4 |
| Feedback UI (👍/👎/✏️) | Explicit training signal collection | Phase 4 |
| Fine-tuning pipeline | QLoRA on accumulated approved interactions | Phase 6 |

---

## Decisions Made This Session

| Decision | Choice | Reasoning |
|----------|--------|-----------|
| Self-improvement model | L1–L4 with approval gates; L5 supervised only | Balance power with safety |
| Self-modification auth | Tier 3 (PIN + TOTP) + git commit | Highest privilege; versioned audit trail |
| Security module modifiability | Hardcoded read-only, no exceptions | Prevents permission escalation attacks |
| Trust escalation | Start fully supervised, auto-approve over time | Build track record before granting autonomy |
| Knowledge organization | Docs folder = agent knowledge base indexed in ChromaDB | Makes docs self-maintaining |
| Session log format | This document format: context + ideas + decisions + open Qs | Reusable template |
| Tooling for brainstorming | Markdown files + VS Code (or Obsidian as alternative) | Local-first, git-compatible, machine-readable |

---

## Open Questions From This Session

- [ ] How many interactions should trigger the reflection cycle? (50? 100? Nightly?)
- [ ] What's the minimum training set size before attempting fine-tuning? (~500 examples suggested)
- [ ] Should the self-model document be shown to Dayzee on every request, or only for certain task types?
- [ ] How should A/B testing work with voice responses? (harder to signal 👍/👎 in voice flow)
- [ ] Skill acquisition from documentation: what's the first external skill to add? (Spotify? Docker? Calendar?)

---

## Ideas Parking Lot (Not Yet Prioritized)

- **Proactive suggestions:** Dayzee observes patterns ("you do X every Monday") and suggests automating them without being asked
- **LoRA adapters as personalities:** Different adapter per context (work mode, creative mode, research mode) that can be swapped in/out
- **Multi-device sync:** Eventually sync memory across devices — but this breaks local-first, needs careful design
- **Dayzee teaching itself from documentation:** Give it a set of docs (e.g., Docker docs) and it creates new tools autonomously, tests in sandbox, proposes to you
- **Second-brain integration:** Direct Obsidian vault integration — Dayzee reads/writes notes as a proper second brain

---

*Session lead: AI-assisted brainstorming*
*Architecture additions logged in [ARCHITECTURE.md](../ARCHITECTURE.md) and [self-improvement.md](../components/self-improvement.md)*
*New decisions logged in [DECISIONS.md](../DECISIONS.md)*
