"""
memory — Dayzee's persistence layer.

Three-layer memory architecture:

  Working memory  — Active conversation messages (in Python list, not persisted here).
  Episodic memory — Past conversations stored in SQLite via conversation.py.
  Semantic memory — Document and codebase index in ChromaDB via vector_store.py.

Submodules:
    conversation — SQLite-backed conversation history (episodic layer).
    vector_store — ChromaDB-backed semantic/vector search (semantic layer).
"""
