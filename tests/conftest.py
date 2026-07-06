"""Shared test infrastructure.

- ``http_server``: serves the local HTML fixtures (tests never hit the
  network).
- ``chromium_available``: session-scoped probe; tests that need a real
  browser skip gracefully when Playwright's chromium is not installed.
- ``chromium_page``: async context manager yielding a page in a locally
  launched headless chromium (no pytest-asyncio dependency; tests drive
  their scenarios with ``asyncio.run``).
"""
from __future__ import annotations

import asyncio
import functools
import http.server
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def http_server():
    """Serve tests/fixtures over a local http.server; yields the base URL."""
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(FIXTURES_DIR)
    )
    handler.log_message = lambda *args, **kwargs: None  # keep test output clean
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        thread.join(timeout=5)


@pytest.fixture(scope="session")
def chromium_available() -> bool:
    """Skip dependent tests when Playwright chromium cannot be launched."""
    pytest.importorskip("playwright.async_api", reason="playwright not installed")

    async def _probe() -> bool:
        from playwright.async_api import async_playwright

        try:
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(headless=True)
                await browser.close()
            return True
        except Exception:
            return False

    if not asyncio.run(_probe()):
        pytest.skip(
            "Playwright chromium is not installed "
            "(run: python -m playwright install chromium)"
        )
    return True


@asynccontextmanager
async def chromium_page(**launch_kwargs):
    """Launch a local headless chromium and yield a fresh page."""
    from playwright.async_api import async_playwright

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, **launch_kwargs)
        page = await browser.new_page()
        try:
            yield page
        finally:
            await browser.close()
