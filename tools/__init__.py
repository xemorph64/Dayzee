"""
tools — Dayzee's capability layer.

Every action Dayzee can take on the world is a tool. Tools are:
  - Registered via the @tool decorator in registry.py.
  - Declared with a tier (LOW / MEDIUM / HIGH / CRITICAL).
  - Invoked by the Orchestrator's ReAct loop.

Submodules:
    registry    — @tool decorator, ToolRegistry, tier enforcement
    file_ops    — Read and write files on disk
    web_search  — DuckDuckGo search (no API key required)
    code_runner — Execute code snippets in a sandboxed subprocess
    app_control — Open and control Windows applications
    system_info — Query CPU, RAM, GPU, disk via psutil/pynvml
"""
