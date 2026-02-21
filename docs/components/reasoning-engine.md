# Component: Reasoning Engine

> *The deep thinker — loaded on demand for complex tasks that require multi-step analysis.*

---

## Role

The Reasoning Specialist is the most capable (and heaviest) model in the team. It's not the default brain — the Orchestrator only routes to it when a task genuinely requires it: complex planning, multi-step problem solving, brainstorming, research synthesis, or anything where quality matters more than speed.

**Model:** `qwen2.5:14b` Q4_K_M (~9 GB, hybrid CPU+GPU)
**Speed:** ~10–15 t/s
**Load time:** ~5–8 seconds from cold

---

## When It's Invoked

The Orchestrator routes to the Reasoner when intent is classified as:
- `deep_reasoning` — complex analysis, multi-step planning
- `meta_task` — questions about Dayzee itself (reads own source + docs)
- Complex sub-steps within a `multi_step` plan

It is **not** invoked for:
- Quick factual questions (Chat Specialist)
- Code writing (Code Specialist)
- Device control (Device Controller)
- Casual conversation (Chat Specialist)

---

## Reasoning Approaches

The Reasoner uses different thinking strategies depending on task type:

### Chain-of-Thought (CoT)
For analytical tasks — forces the model to show its work before answering.

```
System: "Think step by step. Show your reasoning before your final answer."
```

### ReAct Loop (Reason → Act → Observe → Reason)
For tasks that require gathering information before deciding.

```
1. Reason: "To answer this, I need X"
2. Act:    Call a tool (search, read file, etc.)
3. Observe: "The tool returned Y"
4. Reason: "Given Y, I now know Z, but I still need W"
5. Act:    Another tool call
...
6. Conclude: Final answer with full reasoning trail
```

### Tree-of-Thought (ToT)
For decision-making tasks with multiple viable approaches.

```
Option A: [pros, cons, likelihood of success]
Option B: [pros, cons, likelihood of success]
Option C: [pros, cons, likelihood of success]
→ Evaluate: B is best because...
→ Sanity check: Does B actually solve the original problem?
```

### Self-Consistency
For high-stakes decisions: generate 3 independent reasoning chains, take the majority conclusion.

---

## Prompt Template

```
System:
You are the reasoning specialist for Dayzee. Your job is deep analysis and 
thoughtful planning. Think carefully and show your reasoning.

User context:
{user_preferences}
{relevant_memories}
{self_model_if_needed}

Task:
{task_description}

[optional: Current context / previous steps' outputs]
{context}
```

---

## Token Budget

The Reasoner can be expensive. Token budgeting is managed per task:

| Complexity | Max thinking tokens | Max response tokens |
|-----------|--------------------|--------------------|
| Standard | 500 | 1000 |
| Complex | 2000 | 2000 |
| Deep research | 4000 | 3000 |

Budget set by Orchestrator based on complexity classification. Prevents runaway inference costs.

---

## Enhancement Strategies (No Model Change Needed)

- Structured CoT prompting forces reasoning quality up significantly on any model
- Self-verification: after generating an answer, prompt "Does this actually solve the original problem?" as a separate pass
- Tool-augmented reasoning: calculator, code execution, web search integrated into the ReAct loop

---

## Upgrade Path

| Condition | Model Upgrade |
|-----------|-------------|
| After 64 GB RAM | `llama3.3:70b` Q4_K_M (~3–6 t/s, significantly better reasoning) |
| Better MoE option available | `qwen3:30b-a3b` Q4 (if it benchmarks well; see [model-comparison.md](../research/model-comparison.md)) |

---

*Component status: 🟡 Designed — implementation in Phase 1 (after basic routing is stable)*
*Last updated: February 2026*
