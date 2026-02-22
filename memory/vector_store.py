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

import hashlib
import textwrap
from pathlib import Path
from typing import Optional

import chromadb
from chromadb.utils.embedding_functions import OllamaEmbeddingFunction
from loguru import logger

from core.config import DayzeeConfig


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _hash_id(text: str) -> str:
    """Generate a deterministic id from text content."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _chunk_text(text: str, chunk_size: int = 1200, overlap: int = 200) -> list[str]:
    """Split *text* into overlapping character windows.

    ChromaDB's default embedding model (all-MiniLM-L6-v2) has a 256
    word-piece token limit, so ~1 200 chars ≈ 300 tokens gives us a
    comfortable window with some headroom.  The overlap lets the model
    see surrounding context across chunk boundaries.
    """
    if len(text) <= chunk_size:
        return [text]
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end])
        start += chunk_size - overlap
    return chunks


class VectorStore:
    """ChromaDB-backed vector store for semantic memory.

    Manages multiple named collections. Each collection stores text
    chunks with associated metadata, searchable via embedding similarity.

    Attributes:
        config:       Root DayzeeConfig.
        _client:      ChromaDB persistent client.
        _collections: Mapping of collection name → ChromaDB Collection.
    """

    COLLECTIONS = ("dayzee_docs", "user_notes", "project_files")

    def __init__(self, config: DayzeeConfig) -> None:
        """Initialise the ChromaDB client and ensure all collections exist.

        Args:
            config: Loaded DayzeeConfig. Reads paths.data_dir for the
                    ChromaDB persistence directory.
        """
        self.config = config
        db_dir = config.paths.data_dir / "chromadb"
        db_dir.mkdir(parents=True, exist_ok=True)

        self._client = chromadb.PersistentClient(path=str(db_dir))

        # Use Ollama's local nomic-embed-text model for embeddings
        # (avoids downloading the ONNX model from the internet)
        self._embed_fn = OllamaEmbeddingFunction(
            model_name="nomic-embed-text",
            url=config.ollama_host,
        )

        self._collections: dict[str, chromadb.Collection] = {}

        for name in self.COLLECTIONS:
            self._collections[name] = self._client.get_or_create_collection(
                name, embedding_function=self._embed_fn,
            )
            logger.debug("ChromaDB collection '{}' ready ({} docs)", name, self._collections[name].count())

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get_collection(self, name: str) -> chromadb.Collection:
        """Return a validated ChromaDB collection handle."""
        if name not in self._collections:
            raise ValueError(
                f"Unknown collection '{name}'. Valid: {', '.join(self.COLLECTIONS)}"
            )
        return self._collections[name]

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def add(
        self,
        collection: str,
        text: str,
        doc_id: Optional[str] = None,
        metadata: Optional[dict] = None,
    ) -> str:
        """Add a text chunk to a collection.

        Args:
            collection: Name of the target collection (must be in COLLECTIONS).
            text:       The text to embed and store.
            doc_id:     Unique identifier for this document chunk.
                        Auto-generated from a hash if not provided.
            metadata:   Optional key-value metadata attached to this chunk
                        (e.g., {"source": "README.md", "line": 42}).

        Returns:
            The doc_id used (generated or provided).
        """
        col = self._get_collection(collection)
        doc_id = doc_id or _hash_id(text)
        metadata = metadata or {}

        col.upsert(
            ids=[doc_id],
            documents=[text],
            metadatas=[metadata],
        )
        logger.debug("VectorStore.add | col={} id={} len={}", collection, doc_id, len(text))
        return doc_id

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
            List of result dicts, sorted by ascending distance (best first):
            [{"text": str, "metadata": dict, "distance": float}, ...]
        """
        col = self._get_collection(collection)

        # Clamp n to actual doc count to avoid ChromaDB error
        actual_count = col.count()
        if actual_count == 0:
            return []
        n = min(n, actual_count)

        results = col.query(query_texts=[query], n_results=n)

        out: list[dict] = []
        # ChromaDB returns lists-of-lists (one per query)
        docs = results.get("documents", [[]])[0]
        metas = results.get("metadatas", [[]])[0]
        dists = results.get("distances", [[]])[0]

        for text, meta, dist in zip(docs, metas, dists):
            out.append({"text": text, "metadata": meta or {}, "distance": dist})

        return out

    def delete(self, collection: str, doc_id: str) -> None:
        """Remove a document chunk from a collection.

        Args:
            collection: Name of the collection.
            doc_id:     The document ID to remove.
        """
        col = self._get_collection(collection)
        col.delete(ids=[doc_id])
        logger.debug("VectorStore.delete | col={} id={}", collection, doc_id)

    def count(self, collection: str) -> int:
        """Return the number of documents in a collection.

        Args:
            collection: Name of the collection.

        Returns:
            Integer document count.
        """
        return self._get_collection(collection).count()

    def index_directory(
        self,
        collection: str,
        directory: Path,
        glob: str = "**/*.py",
    ) -> int:
        """Recursively index all files matching a glob pattern in a directory.

        Chunks each file into ~1 200-char overlapping windows, then adds
        all chunks to the specified collection.

        Args:
            collection: Target collection name.
            directory:  Root directory to index.
            glob:       File glob pattern (default: all .py files).

        Returns:
            Number of chunks indexed.
        """
        directory = Path(directory)
        if not directory.is_dir():
            logger.warning("index_directory: {} is not a directory", directory)
            return 0

        total = 0
        for filepath in sorted(directory.glob(glob)):
            if not filepath.is_file():
                continue
            try:
                content = filepath.read_text(encoding="utf-8", errors="replace")
            except Exception as exc:  # noqa: BLE001
                logger.warning("Skipping {}: {}", filepath, exc)
                continue

            rel = filepath.relative_to(directory)
            chunks = _chunk_text(content)
            for idx, chunk in enumerate(chunks):
                doc_id = f"{rel}::chunk{idx}"
                meta = {"source": str(rel), "chunk": idx, "total_chunks": len(chunks)}
                self.add(collection, chunk, doc_id=doc_id, metadata=meta)
                total += 1

        logger.info("Indexed {} chunks from {} into '{}'", total, directory, collection)
        return total

    def index_self(self, project_root: Path) -> int:
        """Index Dayzee's own source code into the ``dayzee_docs`` collection.

        Skips re-indexing if the collection already has documents (i.e. a
        previous session already indexed).  To force a re-index, delete the
        ``dayzee_docs`` collection first.

        Args:
            project_root: Path to Dayzee's project root directory.

        Returns:
            Number of chunks indexed (0 if already populated).
        """
        existing = self.count("dayzee_docs")
        if existing > 0:
            logger.debug("dayzee_docs already has {} docs — skipping self-index", existing)
            return 0

        total = 0
        # Index Python source from key directories
        for subdir in ("core", "tools", "memory", "security", "interfaces", "voice"):
            src_dir = project_root / subdir
            if src_dir.is_dir():
                total += self.index_directory("dayzee_docs", src_dir, glob="**/*.py")

        # Index main.py at the root
        main_py = project_root / "main.py"
        if main_py.is_file():
            content = main_py.read_text(encoding="utf-8", errors="replace")
            chunks = _chunk_text(content)
            for idx, chunk in enumerate(chunks):
                doc_id = f"main.py::chunk{idx}"
                meta = {"source": "main.py", "chunk": idx, "total_chunks": len(chunks)}
                self.add("dayzee_docs", chunk, doc_id=doc_id, metadata=meta)
                total += 1

        # Index key markdown docs
        for md_file in sorted(project_root.glob("*.md")):
            if md_file.is_file():
                try:
                    content = md_file.read_text(encoding="utf-8", errors="replace")
                except Exception:  # noqa: BLE001
                    continue
                chunks = _chunk_text(content)
                for idx, chunk in enumerate(chunks):
                    doc_id = f"{md_file.name}::chunk{idx}"
                    meta = {"source": md_file.name, "chunk": idx, "total_chunks": len(chunks)}
                    self.add("dayzee_docs", chunk, doc_id=doc_id, metadata=meta)
                    total += 1

        logger.info("Self-indexed {} total chunks into 'dayzee_docs'", total)
        return total
