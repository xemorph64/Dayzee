"""
tools/web_search.py — Search the web using DuckDuckGo (no API key required).

Tools provided:
    web_search (Tier.LOW) — Query DuckDuckGo and return top results as text.

Dependencies:
    duckduckgo-search   (pip install duckduckgo-search)
"""

from __future__ import annotations

from tools.registry import Tier, tool


DEFAULT_MAX_RESULTS = 5


@tool(
    description=(
        "Search the web using DuckDuckGo and return the top results. "
        "Each result includes the title, URL, and a short snippet. "
        "Use this for current events, factual lookups, or anything that "
        "requires up-to-date information."
    ),
    tier=Tier.LOW,
)
def web_search(query: str, max_results: int = DEFAULT_MAX_RESULTS) -> str:
    """Search DuckDuckGo and return formatted results.

    Args:
        query:       The search query string.
        max_results: Maximum number of results to return (default: 5).

    Returns:
        Formatted string of search results (title + URL + snippet per result),
        or an error string if the search fails.
    """
    raise NotImplementedError
