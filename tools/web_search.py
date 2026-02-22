"""
tools/web_search.py — Search the web using DuckDuckGo (no API key required).

Tools provided:
    web_search (Tier.LOW) — Query DuckDuckGo and return top results as text.

Dependencies:
    ddgs   (pip install ddgs)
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
    try:
        from ddgs import DDGS
    except ImportError:
        return "Error: ddgs is not installed. Run: pip install ddgs"

    try:
        ddgs = DDGS()
        results = list(ddgs.text(query, max_results=max_results))
    except Exception as exc:  # noqa: BLE001
        return f"Error searching the web: {exc}"

    if not results:
        return f"No results found for: {query}"

    lines: list[str] = [f"Search results for: {query}\n"]
    for i, r in enumerate(results, 1):
        title = r.get("title", "(no title)")
        href = r.get("href", r.get("link", ""))
        body = r.get("body", r.get("snippet", ""))
        lines.append(f"{i}. {title}")
        if href:
            lines.append(f"   {href}")
        if body:
            lines.append(f"   {body}")
        lines.append("")

    return "\n".join(lines).strip()
