# Workflow — Daily Build Practice & Copilot Strategy

> How to work on Dayzee effectively every day, and how to use GitHub Copilot to build it.

---

## The Core Daily Loop

```
1. Check ROADMAP.md     → What's today's target?
2. Open context files   → Refresh mental model
3. Feed Copilot context → Build the component
4. Test what you built  → Does it actually work?
5. Update docs/         → What changed? What did you learn?
6. Commit to git        → Snapshot progress
```

---

## Starting a New AI Conversation

Every time you open a new Copilot Chat or any AI tool, the context window is blank.
These two files are your session passport:

```
1. Open .ai/MASTER_CONTEXT.md      ← paste into the chat
2. Open .ai/CURRENT_STATUS.md      ← paste or paste the relevant section
3. State today's goal              ← "I'm building core/brain.py today"
```

Typical opening message:
```
Read the files @.ai/MASTER_CONTEXT.md and @COPILOT_CONTEXT.md.
I'm working on Dayzee, a local AI assistant.
Today I want to implement core/brain.py. Here is the current stub: @core/brain.py
```

This costs ~4K tokens instead of 100K+. The model gets everything it needs.

---

## Daily Session Structure

**First 5 minutes — Plan:**
- Check [ROADMAP.md](ROADMAP.md) — what's today's target?
- Check the previous session's notes — any loose ends?
- Write today's goal in one sentence before opening any code

**Core work (45–120 min) — Build:**
- Open `COPILOT_CONTEXT.md` in a VS Code tab (keep it there)
- Open the files relevant to today's component in other tabs
- Write the Copilot prompt (use the template below)
- Review every line Copilot generates — understand it, modify as needed
- Test the component independently before integrating it
- One component at a time, fully working before moving on

**Last 15 minutes — Review:**
- Run what you built — does it work end-to-end?
- Update docs/ if design changed from what was planned
- Write a quick note: what worked, what didn't, what to do next
- `git add . && git commit -m "descriptive message"`
- Update ROADMAP.md checkbox progress

---

## Session 7+ Bootstrap (V3 Script Mode)

When working on orchestration now, assume **hybrid execution**:
- Direct planner flow for simple/single-step tool tasks
- Script mode for complex multi-step workflows

Open these tabs before touching orchestration code:
- `core/orchestrator.py`
- `core/brain.py`
- `core/script_validator.py`
- `core/tool_proxy.py`
- `core/script_runner.py`
- `tools/registry.py`
- `.ai/V3_DESIGN.md`

Use this first prompt for Session 7+ work:

```
Read @.ai/MASTER_CONTEXT.md, @COPILOT_CONTEXT.md, and @.ai/V3_DESIGN.md.
I'm working on V3 hybrid orchestration (direct planner + script mode).
Focus on safe programmatic tool calling via script_validator/tool_proxy/script_runner.
Preserve PermissionGate behavior and fallback-to-planner on script failures.
```

---

## Script-Mode Validation Checklist

Run this checklist whenever you change script-mode code:

1. **Imports compile**
  - `python -c "from core.orchestrator import Orchestrator; print('OK')"`
2. **Script safety policy holds**
  - blocked imports (`os`, `subprocess`) fail validation
  - blocked builtins (`exec`, `open`) fail validation
3. **Programmatic execution works**
  - scripts can call tool proxies in loops/conditionals
  - final output comes from `result` (or stdout fallback)
4. **Fallback behavior works**
  - script failure path falls back to direct planner path
5. **Run smoke tests**
  - `python scripts/test_script_mode.py`

If all five pass, docs/status can be updated confidently.

---

## Copilot Strategy

### The Context Files Pattern

Copilot reads **every open file** as context. Before working on any component, open these tabs:

| When working on... | Open in tabs |
|-------------------|-------------|
| Any component | `COPILOT_CONTEXT.md` (always) |
| A new tool | `tools/registry.py` (so Copilot sees the `@tool` decorator) |
| Brain/LLM code | `core/config.py` + `core/brain.py` |
| The CLI | `interfaces/cli.py` + `core/orchestrator.py` |
| Security | `security/permissions.py` + `tools/registry.py` |
| Memory | `memory/vector_store.py` + `memory/conversation.py` |

### The Master Prompt Template

Use this structure in Copilot Chat (`Ctrl+Shift+I`) for every new component:

```
@COPILOT_CONTEXT.md

I'm building [component name] for Dayzee.

Read @[relevant_existing_file.py] for context on how related 
components work.

Requirements:
- [specific requirement 1]
- [specific requirement 2]
- [specific requirement 3]

This component should:
- [what it does]
- [what it connects to]
- [hard constraints — security rules, performance limits]

Write clean Python 3.11 with:
- Type hints on everything
- Docstrings on every class and public function
- Graceful error handling (never crash, return descriptive errors)
- No hardcoded values — everything from config

[Optional: "Before writing code, describe how you'd approach this 
and I'll confirm it matches the architecture."]
```

### The `@` Reference Syntax

In Copilot Chat, `@filename` tells Copilot to read that specific file:

```
"Looking at @tools/registry.py, add a new tool that monitors GPU temperature"
"Is my implementation in @core/brain.py consistent with @docs/ARCHITECTURE.md?"
"Explain what @memory/vector_store.py does and suggest improvements"
```

### Write Docstrings First

Write the docstring before asking Copilot to write the function body. This produces dramatically better code:

```python
def read_file(self, path: str) -> str:
    """Read a file and return its contents as a string.
    
    Handles common failure cases gracefully:
    - FileNotFoundError → returns descriptive error string
    - Binary files → returns "[binary file, cannot display]"
    - Files > 50KB → returns first 50KB with a truncation note
    - Permission errors → returns descriptive error string
    
    Args:
        path: Absolute or relative path to the file.
    
    Returns:
        File contents as string, or an error description string.
    """
    # Now let Copilot write this ↓
```

### Ask for Explanation First

For architecturally important components, ask Copilot to explain its approach before it writes a line of code:

```
"Before writing the tool registry, describe in 2-3 sentences how you'd 
structure the @tool decorator and execution flow. I'll tell you if that 
matches the architecture before we write any code."
```

### Use #region Comments as Instructions

Copilot reads inline comments as guidance:

```python
# region: Parse LLM response to extract tool call
# Expected JSON format: {"tool": "read_file", "args": {"path": "..."}}
# Handle malformed JSON gracefully — return None if can't parse
# Handle missing "args" key — default to empty dict
# endregion
```

---

## Component-by-Component Copilot Prompts

### config.py

```
@COPILOT_CONTEXT.md

Build core/config.py — central configuration for Dayzee.

Use Python dataclasses (not pydantic yet — keep it simple).

Include:
- ModelConfig: model name, temperature, context_length, system_prompt
- Four preset ModelConfigs:
    REASON: temp=0.3, longer context, chain-of-thought system prompt
    CODE:   temp=0.2, code-focused system prompt, shorter context
    CHAT:   temp=0.7, conversational system prompt
    TOOLS:  temp=0.1, structured output, tool-calling format
- PathConfig: data_dir, logs_dir, prompts_dir, db_path
- SecurityConfig: require_confirm_above (default MEDIUM), audit_log_path
- JarvisConfig: combines all above, loads from YAML file if present,
  falls back to sensible defaults if no config file exists

Include a load_config() function and a save_config() function.
Everything has type hints and docstrings.
```

### brain.py

```
@COPILOT_CONTEXT.md
@core/config.py

Build core/brain.py — the LLM interface wrapping Ollama.

class Brain:
  - __init__(config: JarvisConfig) — connect to Ollama, verify model exists
  - chat(messages: list[dict], mode: str = "chat") → Generator[str, None, None]
      Streams tokens from Ollama. Yields each token as it arrives.
  - think(prompt: str) → Generator[str, None, None]
      Same as chat but uses REASON mode. Adds chain-of-thought framing.
  - call_tool(prompt: str, tools: list[dict]) → dict | None
      Sends prompt + tool descriptions. Parses the structured tool-call 
      JSON from the response. Returns {"tool": name, "args": {...}} or None.
  - count_tokens(text: str) → int
      Rough estimate: len(text.split()) * 1.3
  - trim_history(messages: list[dict], max_tokens: int) → list[dict]
      Removes oldest messages until under max_tokens, always keeps system msg.

Error handling:
- Ollama not running → raise helpful OllamaNotRunningError with fix instructions
- Model not found → helpful error with "ollama pull <model>" command
- Connection timeout → retry 3 times with exponential backoff
- Any other error → log it, raise with context

Use the `ollama` Python package. Stream all responses.
```

### tools/registry.py

```
@COPILOT_CONTEXT.md
@core/config.py

Build tools/registry.py — the tool decorator and registry system.

1. RiskLevel enum: LOW, MEDIUM, HIGH, CRITICAL

2. @dataclass Tool:
   - name: str
   - description: str  
   - parameters: dict  (JSON Schema format for LLM tool calling)
   - risk_level: RiskLevel
   - handler: Callable
   - reversible: bool = True

3. @tool decorator:
   @tool(name="read_file", description="...", risk=RiskLevel.LOW, 
         parameters={"path": {"type": "string", "description": "..."}})
   def my_function(path: str) -> str: ...
   
   The decorator registers the function in the global registry.

4. class ToolRegistry:
   - register(tool: Tool) — add a tool
   - get(name: str) → Tool | None
   - all() → list[Tool]
   - descriptions_for_llm() → str  (formatted tool list for system prompt)
   - execute(name: str, **kwargs) → str
       - Check risk level
       - LOW: execute immediately, return result
       - MEDIUM: print preview to console, prompt "Proceed? [Y/n]", 
                 execute if yes, return "[cancelled]" if no
       - HIGH/CRITICAL: print preview, require password (placeholder 
                        that prints "auth required - not yet implemented")
       - Catch all exceptions, return error string

5. Global registry instance: REGISTRY = ToolRegistry()

Type hints and docstrings throughout.
```

### interfaces/cli.py

```
@COPILOT_CONTEXT.md
@core/brain.py
@tools/registry.py

Build interfaces/cli.py — the terminal UI for Dayzee.

Use 'rich' for output formatting and 'prompt_toolkit' for input.

Features:
1. startup_banner() — ASCII art "DAYZEE" + version + connected model name
2. Main input loop:
   - Prompt: "[dim]you ▶[/dim] " (using rich markup)
   - JARVIS prefix: "🤖 [bold cyan]Dayzee:[/bold cyan] "
   - Streaming: print tokens as they arrive using rich Live or print(token, end="")
   - Multi-line: Shift+Enter for newline, Enter to submit
3. Built-in commands (start with /) — handle before sending to LLM:
   /exit, /quit → clean shutdown
   /clear        → clear screen
   /mode <name>  → switch LLM mode (reason/code/chat)
   /tools        → print available tools and descriptions
   /status       → show model, memory usage, session info
4. Code blocks in LLM responses → render with syntax highlighting (rich Syntax)
5. While LLM is generating:
   - Show "thinking..." spinner 
   - Stop spinner when first token arrives
6. Ctrl+C → graceful shutdown, save session history

Keep it responsive. The spinner should disappear the moment tokens start.
```

### main.py

```
@COPILOT_CONTEXT.md
@core/brain.py
@core/config.py
@tools/registry.py
@interfaces/cli.py

Build main.py — the entry point and Phase 1 agent loop.

Phase 1 loop (keep it simple, no LangGraph yet):

1. setup():
   - Load config
   - Initialize Brain (raise helpful error if Ollama not running)
   - Import and register all tools from tools/ modules
   - Return ready brain + registry

2. agent_loop(user_input, brain, registry, history):
   - Add available tool descriptions to the system prompt
   - Send user_input + history to brain.chat()
   - While streaming response:
       - Check if response starts to look like a tool call (JSON starting with {"tool":)
       - If yes: buffer until complete JSON, then execute the tool, get result,
                 feed result back to brain, continue generating
       - If no: stream directly to CLI output
   - Return complete response text

3. main():
   - Call setup()
   - Show startup banner
   - Enter CLI loop: get input → agent_loop → display → repeat
   - Handle /commands before sending to agent
   - Ctrl+C or /exit → save conversation summary, clean shutdown

Keep the agent loop simple. Handle one tool call per response for now.
We'll add multi-step ReAct loops in Phase 3.
```

---

## Git Commit Message Guide

```
Format: <type>(<scope>): <description>

Types:
  feat      → new feature or component
  fix       → bug fix
  docs      → documentation changes only
  refactor  → code restructure, no behavior change
  test      → adding or fixing tests
  config    → configuration changes
  self      → Dayzee-proposed self-modification (generated by Dayzee)

Examples:
  feat(tools): add file_tools with read, write, list, search
  fix(brain): handle Ollama timeout with retry backoff
  docs(arch): add .jarvis/ project context system to architecture
  refactor(registry): extract risk confirmation into separate method
  self(prompts): reduce verbosity in code specialist system prompt
```

---

## When You're Stuck

1. **Read the relevant doc** — `docs/components/` has deep-dive design for each component
2. **Simplify** — what's the absolute minimum version that proves the concept works?
3. **Isolate** — write a 10-line test file that exercises just the broken part
4. **Ask Copilot to explain the error** — "explain this Python error and how to fix it: [error]"
5. **Start over on the function** — sometimes a fresh prompt gets a better result than patching
6. **Commit what works** — don't let a broken component block committing the parts that work

---

## Quick Reference

```
Start session:
  code .                                    ← open VS Code
  (open COPILOT_CONTEXT.md in a tab)
  Check docs/ROADMAP.md

Run Dayzee:
  ollama serve                              ← start Ollama (if not running)
  python main.py                            ← run Dayzee

Test a model:
  ollama run qwen3:8b                       ← interactive test
  ollama run qwen2.5-coder:7b

Run tests:
  pytest tests/ -v

End session:
  git add .
  git commit -m "feat(scope): description"
  Update docs/ROADMAP.md checkboxes

Script-mode smoke tests:
  python scripts/test_script_mode.py
```

---

*Last updated: February 23, 2026*
