# Component: Memory System

> *Three layers of local memory: working context, episodic history, and semantic knowledge — no external services.*

---

## Architecture Overview

```
┌──────────────────┐  ┌──────────────────┐
│  WORKING MEMORY   │  │  EPISODIC MEMORY  │
│  (Context Window) │  │  (Conversations)  │
│                   │  │                   │
│  LangGraph state  │  │  SQLite via       │
│  dict — current   │  │  LangGraph        │
│  task + last few  │  │  checkpointer     │
│  exchanges        │  │                   │
└──────────────────┘  └──────────────────┘

┌──────────────────┐  ┌──────────────────┐
│  SEMANTIC MEMORY  │  │  SELF-KNOWLEDGE   │
│  (Knowledge Base) │  │  (Code + Docs)    │
│                   │  │                   │
│  ChromaDB         │  │  Same ChromaDB,   │
│  Your notes,      │  │  but indexed from │
│  docs, codebase   │  │  Dayzee's own     │
│  re: your work    │  │  source + docs/   │
└──────────────────┘  └──────────────────┘
```

---

## Layer 1: Working Memory

**What:** The active LangGraph state dictionary. Holds the current conversation context, task plan, tool call history for the current session, and injected memories from lower layers.

**How it works:**
- In-memory Python dict — fast, no I/O
- LangGraph manages state transitions automatically
- Context window managed explicitly: old messages summarized or dropped to stay within model context limits

**Context window strategy:**
- Keep last N full exchanges in working memory
- Summarize older exchanges into a compact summary
- Retrieve relevant long-term memories (from layers 2 and 3) and inject at start of each request

---

## Layer 2: Episodic Memory

**What:** Past conversations, learned preferences, dated interaction history. Searchable by date, topic, and keyword.

**Storage:** SQLite, via LangGraph's built-in checkpointer. The same file that LangGraph uses for state persistence doubles as long-term episodic storage.

**Key capabilities:**
- "What did I ask you last Tuesday?" → full session retrievable
- "What have I told you about my project?" → semantic search over past conversations
- Preferences explicitly stated ("I prefer Python over shell") → extracted and added to `self-model.yaml`

**Schema sketch:**
```sql
-- LangGraph checkpointer handles this automatically
-- Additional tables for preference extraction:

CREATE TABLE user_preferences (
    key     TEXT PRIMARY KEY,
    value   TEXT,
    source  TEXT,     -- which conversation it came from
    updated DATETIME
);

CREATE TABLE preference_history (
    key       TEXT,
    old_value TEXT,
    new_value TEXT,
    changed   DATETIME
);
```

---

## Layer 3: Semantic Memory

**What:** Vector store of your notes, documents, and codebase. Retrieved by relevance, not keyword.

**Storage:** ChromaDB (local, no server needed). Everything lives in a single directory, backed up with the rest of your data.

**Collections:**
| Collection | What It Contains | Updated |
|-----------|-----------------|---------|
| `personal_docs` | Notes, documents you've pointed Dayzee to | On request |
| `codebase` | Your active project code (chunked by function/class) | On request or on file change |
| `dayzee_source` | Dayzee's own Python source code | Auto, on every self-modification |
| `dayzee_docs` | This docs/ folder | Auto, when docs change |
| `web_cache` | Pages Dayzee has fetched and should remember | On retrieval |

**Embedding model:** `all-MiniLM-L6-v2` (~80 MB, runs on CPU, very fast).
For higher quality: `nomic-embed-text-v1.5` (better recall, slightly larger).

---

## Memory Retrieval Flow

On every request:

```python
def prepare_context(user_input: str, session_id: str) -> str:
    # 1. Semantic search: what knowledge is relevant?
    semantic_hits = chroma.query(
        query_texts=[user_input],
        n_results=5,
        include=["documents", "distances"]
    )
    
    # 2. Episodic search: any relevant past conversations?
    episodic_hits = sqlite_search(user_input, limit=3)
    
    # 3. User preferences: always injected
    preferences = load_user_preferences()
    
    # 4. Self-model: injected for meta/self tasks
    if is_meta_task(user_input):
        self_model = load_self_model()
    
    # 5. Assemble into context prefix
    return format_context(semantic_hits, episodic_hits, preferences, self_model)
```

---

## Memory Commands

Natural language commands Dayzee understands:

```
"Remember that I prefer X"              → updates user_preferences
"Don't remember that"                   → deletes last stored preference
"What do you know about me?"            → outputs user_preferences + summary
"Forget our conversation from Tuesday"  → soft-deletes that session
"Index my project at C:/path/to/code"   → walks directory, chunks, embeds into codebase collection
"What have you learned about X?"        → semantic search + summary
```

---

## Privacy Controls

- All vectors and raw text stay on-device (ChromaDB stores in a local directory)
- Sensitive directories (passwords, private keys) are excluded from indexing by default
- `memory_exclusions.yaml` config allows adding any path or file pattern to never-index list
- On uninstall or reset: `chroma.delete_collection("*")` wipes all memories cleanly

---

*Component status: 🟡 Designed — implementation in Phase 3*
*Decision: [ADR-007](../DECISIONS.md#adr-007-memory-architecture--chromadb--sqlite-no-external-services)*
*Last updated: February 2026*
