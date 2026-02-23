"""
tools/browser.py — Headless browser control via Playwright.

Tools provided:
    browse_url      (Tier.LOW)    — Navigate to a URL and return page text/HTML.
    browse_search   (Tier.LOW)    — Search DuckDuckGo and return results with snippets.
    browse_extract  (Tier.LOW)    — Extract specific content from a page via CSS selector.
    browse_click    (Tier.MEDIUM) — Click an element on a page (navigates/interacts).
    browse_fill     (Tier.MEDIUM) — Fill a form field on a page.
    browse_screenshot (Tier.MEDIUM) — Take a screenshot of a web page.

Dependencies:
    playwright  (pip install playwright && playwright install chromium)

Architecture notes:
    - Uses a module-level lazy-initialised browser to avoid repeated cold starts.
    - Headless Chromium only — no visible browser window.
    - Page text is truncated to keep responses within LLM context limits.
    - The browser is reused across calls within a session for speed.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from loguru import logger

from tools.registry import Tier, tool


# ---------------------------------------------------------------------------
# Module-level browser management (lazy singleton)
# ---------------------------------------------------------------------------

_playwright = None
_browser = None
_page = None

MAX_TEXT_LENGTH = 8000  # Characters — keeps LLM context manageable
PAGE_TIMEOUT = 15000    # 15 seconds max per navigation


def _ensure_browser():
    """Lazily initialise the Playwright browser and return the active page.

    Returns:
        A Playwright Page object ready for navigation.

    Raises:
        RuntimeError: If Playwright or Chromium is not installed.
    """
    global _playwright, _browser, _page

    if _page is not None and _browser is not None:
        try:
            # Check if browser is still alive
            _browser.contexts  # noqa: B018 — access to check liveness
            return _page
        except Exception:  # noqa: BLE001
            _page = None
            _browser = None

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise RuntimeError(
            "Playwright is not installed. Run: pip install playwright && playwright install chromium"
        )

    if _playwright is None:
        _playwright = sync_playwright().start()

    try:
        _browser = _playwright.chromium.launch(
            headless=True,
            args=["--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage"],
        )
    except Exception as exc:
        raise RuntimeError(
            f"Failed to launch Chromium. Run: playwright install chromium\n{exc}"
        ) from exc

    context = _browser.new_context(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
        viewport={"width": 1280, "height": 720},
    )
    _page = context.new_page()
    _page.set_default_timeout(PAGE_TIMEOUT)
    return _page


def _truncate(text: str, max_len: int = MAX_TEXT_LENGTH) -> str:
    """Truncate text to max_len characters with an indicator."""
    if len(text) <= max_len:
        return text
    return text[:max_len] + f"\n\n... [truncated, {len(text)} total chars]"


def _extract_readable_text(page) -> str:
    """Extract the main readable text from a page, stripping nav/scripts.

    Tries to find <main>, <article>, or falls back to <body>.
    """
    for selector in ("main", "article", "[role='main']", "body"):
        try:
            element = page.query_selector(selector)
            if element:
                text = element.inner_text()
                if text and len(text.strip()) > 50:
                    return text.strip()
        except Exception:  # noqa: BLE001
            continue
    # Final fallback: full page text
    return page.inner_text("body").strip()


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

@tool(
    description=(
        "Navigate to a URL in a headless browser and return the page's readable text content. "
        "Use this to read web pages, articles, documentation, etc. "
        "Returns the main text content (not raw HTML). Truncated if very long."
    ),
    tier=Tier.LOW,
)
def browse_url(url: str) -> str:
    """Open a URL in a headless browser and return its text content.

    Args:
        url: The full URL to navigate to (must start with http:// or https://).

    Returns:
        The readable text content of the page, or an error string.
    """
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    try:
        page = _ensure_browser()
    except RuntimeError as exc:
        return f"Error: {exc}"

    try:
        start = time.time()
        page.goto(url, wait_until="domcontentloaded")
        # Wait briefly for dynamic content
        page.wait_for_timeout(1000)
        elapsed = time.time() - start

        title = page.title() or "(no title)"
        text = _extract_readable_text(page)

        if not text:
            return f"Page loaded ({title}) but no readable text found at {url}"

        result = f"Page: {title}\nURL: {url}\nLoaded in {elapsed:.1f}s\n\n{_truncate(text)}"
        logger.debug("browse_url() | {} | {} chars", url, len(text))
        return result

    except Exception as exc:  # noqa: BLE001
        return f"Error loading {url}: {exc}"


@tool(
    description=(
        "Search DuckDuckGo using a headless browser and return the results with titles, "
        "URLs, and snippets. More reliable than the API-based web_search when DDG blocks "
        "automated requests. Use for any web search query."
    ),
    tier=Tier.LOW,
)
def browse_search(query: str, max_results: int = 5) -> str:
    """Search DuckDuckGo via headless browser and return formatted results.

    Args:
        query:       The search query string.
        max_results: Maximum results to return (default: 5, max: 10).

    Returns:
        Formatted search results, or an error string.
    """
    max_results = min(max(1, max_results), 10)

    try:
        page = _ensure_browser()
    except RuntimeError as exc:
        return f"Error: {exc}"

    try:
        search_url = f"https://html.duckduckgo.com/html/?q={query}"
        page.goto(search_url, wait_until="domcontentloaded")
        page.wait_for_timeout(1500)

        # DDG HTML version uses .result class
        results = page.query_selector_all(".result")
        if not results:
            # Try alternative selectors
            results = page.query_selector_all(".web-result")

        if not results:
            return f"No search results found for: {query}"

        lines = [f"Search results for: {query}\n"]
        count = 0

        for r in results:
            if count >= max_results:
                break

            try:
                title_el = r.query_selector(".result__a") or r.query_selector("a")
                snippet_el = r.query_selector(".result__snippet") or r.query_selector(".result__body")

                title = title_el.inner_text().strip() if title_el else "(no title)"
                href = title_el.get_attribute("href") if title_el else ""
                snippet = snippet_el.inner_text().strip() if snippet_el else ""

                if not title or title == "(no title)":
                    continue

                count += 1
                lines.append(f"{count}. {title}")
                if href:
                    lines.append(f"   {href}")
                if snippet:
                    lines.append(f"   {snippet}")
                lines.append("")
            except Exception:  # noqa: BLE001
                continue

        if count == 0:
            return f"No parseable results found for: {query}"

        return "\n".join(lines).strip()

    except Exception as exc:  # noqa: BLE001
        return f"Error searching for '{query}': {exc}"


@tool(
    description=(
        "Extract specific content from the current page or a given URL using a CSS selector. "
        "Returns the text content of all matching elements. "
        "Examples: 'h1', '.article-title', '#content', 'table', 'ul > li'."
    ),
    tier=Tier.LOW,
)
def browse_extract(selector: str, url: str = "") -> str:
    """Extract text from elements matching a CSS selector.

    Args:
        selector: CSS selector to match elements (e.g., 'h1', '.content', '#main').
        url:      Optional URL to navigate to first. If empty, uses the current page.

    Returns:
        Text content of matching elements, or an error string.
    """
    try:
        page = _ensure_browser()
    except RuntimeError as exc:
        return f"Error: {exc}"

    try:
        if url:
            if not url.startswith(("http://", "https://")):
                url = "https://" + url
            page.goto(url, wait_until="domcontentloaded")
            page.wait_for_timeout(1000)

        elements = page.query_selector_all(selector)
        if not elements:
            return f"No elements found matching selector: {selector}"

        texts = []
        for i, el in enumerate(elements[:20]):  # Cap at 20 elements
            text = el.inner_text().strip()
            if text:
                texts.append(f"[{i + 1}] {text}")

        if not texts:
            return f"Elements found for '{selector}' but they contain no text."

        result = f"Found {len(texts)} element(s) matching '{selector}':\n\n" + "\n\n".join(texts)
        return _truncate(result)

    except Exception as exc:  # noqa: BLE001
        return f"Error extracting '{selector}': {exc}"


@tool(
    description=(
        "Click an element on the current web page identified by a CSS selector. "
        "Use this to interact with web pages — click buttons, links, dropdowns, etc. "
        "Navigate to a URL first with browse_url if needed."
    ),
    tier=Tier.MEDIUM,
)
def browse_click(selector: str, url: str = "") -> str:
    """Click an element on the current page or a given URL.

    Args:
        selector: CSS selector of the element to click (e.g., 'button.submit', 'a.next').
        url:      Optional URL to navigate to first.

    Returns:
        Confirmation string with the new page title/URL, or an error string.
    """
    try:
        page = _ensure_browser()
    except RuntimeError as exc:
        return f"Error: {exc}"

    try:
        if url:
            if not url.startswith(("http://", "https://")):
                url = "https://" + url
            page.goto(url, wait_until="domcontentloaded")
            page.wait_for_timeout(1000)

        element = page.query_selector(selector)
        if not element:
            return f"No element found matching selector: {selector}"

        element.click()
        page.wait_for_timeout(1500)  # Wait for navigation/dynamic content

        new_title = page.title() or "(no title)"
        new_url = page.url
        return f"Clicked '{selector}'. Page now: {new_title} ({new_url})"

    except Exception as exc:  # noqa: BLE001
        return f"Error clicking '{selector}': {exc}"


@tool(
    description=(
        "Fill a form input field on the current web page. "
        "Use this to type into search boxes, login forms, text areas, etc. "
        "Identify the input by CSS selector (e.g., 'input[name=\"q\"]', '#search-box')."
    ),
    tier=Tier.MEDIUM,
)
def browse_fill(selector: str, value: str, url: str = "") -> str:
    """Fill a form field on the current page or a given URL.

    Args:
        selector: CSS selector of the input element (e.g., 'input[name=\"q\"]').
        value:    The text to type into the input field.
        url:      Optional URL to navigate to first.

    Returns:
        Confirmation string, or an error string.
    """
    try:
        page = _ensure_browser()
    except RuntimeError as exc:
        return f"Error: {exc}"

    try:
        if url:
            if not url.startswith(("http://", "https://")):
                url = "https://" + url
            page.goto(url, wait_until="domcontentloaded")
            page.wait_for_timeout(1000)

        element = page.query_selector(selector)
        if not element:
            return f"No input element found matching selector: {selector}"

        element.fill(value)
        return f"Filled '{selector}' with: {value[:100]}"

    except Exception as exc:  # noqa: BLE001
        return f"Error filling '{selector}': {exc}"


@tool(
    description=(
        "Take a screenshot of the current web page and save it as a PNG file. "
        "Useful for capturing visual state of a web page. "
        "Navigate to a URL first with browse_url if needed."
    ),
    tier=Tier.MEDIUM,
)
def browse_screenshot(filename: str = "", url: str = "") -> str:
    """Capture a screenshot of the current browser page.

    Args:
        filename: Output filename (saved in data/screenshots/). Auto-generated if empty.
        url:      Optional URL to navigate to first.

    Returns:
        Path to the saved screenshot, or an error string.
    """
    try:
        page = _ensure_browser()
    except RuntimeError as exc:
        return f"Error: {exc}"

    try:
        if url:
            if not url.startswith(("http://", "https://")):
                url = "https://" + url
            page.goto(url, wait_until="domcontentloaded")
            page.wait_for_timeout(1500)

        screenshots_dir = Path("data/screenshots")
        screenshots_dir.mkdir(parents=True, exist_ok=True)

        if not filename:
            timestamp = time.strftime("%Y%m%d_%H%M%S")
            title_slug = "".join(c if c.isalnum() else "_" for c in (page.title() or "page")[:30])
            filename = f"web_{title_slug}_{timestamp}.png"

        if not filename.endswith(".png"):
            filename += ".png"

        filepath = screenshots_dir / filename
        page.screenshot(path=str(filepath), full_page=False)

        return f"Screenshot saved: {filepath} ({filepath.stat().st_size // 1024} KB)"

    except Exception as exc:  # noqa: BLE001
        return f"Error taking screenshot: {exc}"
