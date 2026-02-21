"""
memory/vector_store.py — ChromaDB-backed semantic/vector memory.

Indexes documents, notes, and Dayzee's own source code. Enables RAG:
when a user asks about something, we retrieve the most relevant chunks
and inject them into the LLM's context before answering.

Collections:
    dayzee_docs   — Dayzee's own documentation and source code.
    user_notes    — Notes the user has asked Dayzee to remember.
    project_files — Code and documentation from the current project.

Usage:
    from memory.vector_store import VectorStore
    from core.config import load_config

    cfg = load_config()
    vs = VectorStore(cfg)
    vs.add("user_notes", "User prefers dark mode in all UIs.", metadata={"source": "preference"})
    results = vs.search("user_notes", "UI preferences", n=3)
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from loguru import logger

from core.config import DayzeeConfig


class VectorStore:
    """ChromaDB-backed vector store for semantic memory.

    Manages multiple named collections. Each collection stores text
    chunks with associated metadata, searchable via embedding similarity.

    Attributes:
        config:  Root DayzeeConfig.
        _client: ChromaDB persistent client (lazy-initialised).
    """

    COLLECTIONS = ("dayzee_docs", "user_notes", "project_files")

    def __init__(self, config: DayzeeConfig) -> None:
        """Initialise the ChromaDB client and ensure all collections exist.

        Args:
            config: Loaded DayzeeConfig. Reads paths.data_dir for the
                    ChromaDB persistence directory.
        """
        raise NotImplementedError

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def add(
        self,
        collection: str,
        text: str,
        doc_id: Optional[str] = None,
        metadata: Optional[dict] = None,
    ) -> None:
        """Add a text chunk to a collection.

        Args:
            collection: Name of the target collection (must be in COLLECTIONS).
            text:       The text to embed and store.
            doc_id:     Unique identifier for this document chunk.
                        Auto-generated from a hash if not provided.
            metadata:   Optional key-value metadata attached to this chunk
                        (e.g., {"source": "README.md", "line": 42}).
        """
        raise NotImplementedError

    def search(
        self,
        collection: str,
        query: str,
        n: int = 5,
    ) -> list[dict]:
        """Perform semantic similarity search in a collection.

        Args:
            collection: Name of the collection to search.
            query:      The plain-text query to embed and search against.
            n:          Maximum number of results to return (default: 5).

        Returns:
            List of result dicts, sorted by descending similarity:
            [{"text": str, "metadata": dict, "distance": float}, ...]
        """
        raise NotImplementedError

    def delete(self, collection: str, doc_id: str) -> None:
        """Remove a document chunk from a collection.

        Args:
            collection: Name of the collection.
            doc_id:     The document ID to remove.
        """
        raise NotImplementedError

    def count(self, collection: str) -> int:
        """Return the number of documents in a collection.

        Args:
            collection: Name of the collection.

        Returns:
            Integer document count.
        """
        raise NotImplementedError

    def index_directory(
        self,
        collection: str,
        directory: Path,
        glob: str = "**/*.py",
    ) -> int:
        """Recursively index all files matching a glob pattern in a directory.

        Chunks each file into ~500-token overlapping windows, then adds
        all chunks to the specified collection.

        Args:
            collection: Target collection name.
            directory:  Root directory to index.
            glob:       File glob pattern (default: all .py files).

        Returns:
            Number of chunks indexed.
        """
        raise NotImplementedError
