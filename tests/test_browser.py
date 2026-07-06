"""Tests for CDP attach: unit-level discovery plus a real attach round-trip.

The real attach test launches Playwright's own chromium with a debug port and
then attaches to it over CDP -- exercising the exact production flow without
requiring a user's browser. It skips gracefully when chromium is missing.
"""
from __future__ import annotations

import asyncio
import socket

import pytest

from cdp_attach_kit import BrowserError, attach, discover_cdp_port, resolve_executable
from cdp_attach_kit.browser import _is_cdp_browser, _port_in_use


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# -- Unit-level (no browser needed) ---------------------------------------------


def test_is_cdp_browser_detection():
    assert _is_cdp_browser({"webSocketDebuggerUrl": "ws://127.0.0.1:9222/x"})
    assert not _is_cdp_browser({})
    assert not _is_cdp_browser(None)
    assert not _is_cdp_browser({"Browser": "SomethingElse"})


def test_port_in_use_false_for_unbound_port():
    assert _port_in_use(_free_port()) is False


def test_discover_cdp_port_returns_none_when_nothing_listens():
    ports = [_free_port() for _ in range(3)]
    assert discover_cdp_port(ports) is None


def test_attach_explicit_dead_port_raises_typed_error():
    async def scenario():
        async with attach(port=_free_port()):
            pass

    with pytest.raises(BrowserError):
        asyncio.run(scenario())


def test_resolve_executable_rejects_unknown_alias():
    with pytest.raises(BrowserError):
        resolve_executable("definitely-not-a-browser-alias-xyz")


# -- Real attach round-trip (needs chromium) --------------------------------------


def test_attach_to_running_browser_and_leave_it_open(
    http_server, chromium_available
):
    async def scenario():
        from playwright.async_api import async_playwright

        port = _free_port()
        async with async_playwright() as pw:
            # Stand-in for "the user's already-running browser".
            user_browser = await pw.chromium.launch(
                headless=True, args=[f"--remote-debugging-port={port}"]
            )
            try:
                async with attach(port=port) as ab:
                    assert ab.port == port
                    await ab.page.goto(f"{http_server}/nested.html")
                    # attach -> resolve -> act, through the handle's helpers
                    assert await ab.element_visible("#deep-btn", timeout_ms=10_000)
                    strategy = await ab.click("#deep-btn", timeout_ms=10_000)
                    assert strategy == "normal"
                    ctx = await ab.find_in_frames("#status")
                    assert await ctx.locator("#status").inner_text() == "clicked"

                # Exiting attach() must close only the automation tab: the
                # "user's" browser is still alive and usable.
                assert user_browser.is_connected()
                probe = await user_browser.new_page()
                await probe.goto(f"{http_server}/nested.html")
                assert "Nested frames fixture" in await probe.title()
            finally:
                await user_browser.close()

    asyncio.run(scenario())


def test_attach_port_scan_finds_running_browser(http_server, chromium_available):
    async def scenario():
        from playwright.async_api import async_playwright

        port = _free_port()
        async with async_playwright() as pw:
            user_browser = await pw.chromium.launch(
                headless=True, args=[f"--remote-debugging-port={port}"]
            )
            try:
                # No explicit port: scan a small range containing it.
                async with attach(ports=range(port - 1, port + 2)) as ab:
                    assert ab.port == port
                    await ab.page.goto(f"{http_server}/late.html")
                    await ab.wait_for_ajax(settle_ms=400)
                    assert await ab.page.locator("#late-node").count() == 1
            finally:
                await user_browser.close()

    asyncio.run(scenario())
