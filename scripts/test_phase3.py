"""Smoke test for Phase 3 — Memory + Project Awareness."""

import sys
import shutil
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.config import load_config
from memory.vector_store import VectorStore

def main():
    cfg = load_config()

    # Clean slate for test
    chromadb_dir = cfg.paths.data_dir / "chromadb"
    if chromadb_dir.exists():
        shutil.rmtree(chromadb_dir)

    vs = VectorStore(cfg)
    print("[1/7] VectorStore initialised OK")
    print(f"  Collections: {vs.COLLECTIONS}")

    # Test add
    doc_id = vs.add("user_notes", "I prefer dark mode in all UIs", metadata={"source": "test"})
    print(f"[2/7] add() OK — id={doc_id}")

    # Test count
    c = vs.count("user_notes")
    assert c == 1, f"Expected 1, got {c}"
    print(f"[3/7] count() OK — {c}")

    # Test search
    results = vs.search("user_notes", "dark mode preferences", n=3)
    assert len(results) >= 1, "Expected at least 1 result"
    assert "dark mode" in results[0]["text"].lower()
    print(f"[4/7] search() OK — {len(results)} result(s), top dist={results[0]['distance']:.3f}")

    # Test delete
    vs.delete("user_notes", doc_id)
    assert vs.count("user_notes") == 0, "Expected 0 after delete"
    print("[5/7] delete() OK")

    # Test index_directory
    n = vs.index_directory("dayzee_docs", Path("core"), glob="**/*.py")
    assert n > 0, "Expected >0 chunks"
    print(f"[6/7] index_directory() OK — {n} chunks from core/")

    # Test search against indexed code
    code_results = vs.search("dayzee_docs", "classify intent", n=3)
    assert len(code_results) >= 1
    print(f"[7/7] search indexed code OK — top result from: {code_results[0]['metadata'].get('source', '?')}")

    # Test bootstrap wiring
    from core.brain import Brain
    from core.orchestrator import Orchestrator
    orch = Orchestrator(cfg, Brain(cfg))
    orch.set_vector_store(vs)
    assert orch._vector_store is not None
    print("[BONUS] Orchestrator.set_vector_store() wired OK")

    print("\n=== ALL PHASE 3 TESTS PASSED ===")

    # Cleanup (best-effort; Windows may lock ChromaDB files)
    try:
        shutil.rmtree(chromadb_dir)
    except (PermissionError, OSError):
        print("(cleanup skipped — ChromaDB files still locked, harmless)")


if __name__ == "__main__":
    main()
