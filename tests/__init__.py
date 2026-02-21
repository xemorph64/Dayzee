"""
tests — Unit and integration tests for Dayzee.

Run all tests:
    pytest tests/

Run with coverage:
    pytest tests/ --cov=. --cov-report=term-missing

Test structure:
    tests/test_config.py      — Config loading/saving
    tests/test_brain.py       — Brain LLM calls (mocked Ollama)
    tests/test_orchestrator.py — Intent classification and routing
    tests/test_tools.py       — Individual tool implementations
    tests/test_memory.py      — ConversationMemory and VectorStore
    tests/test_security.py    — Tier gate enforcement
"""
