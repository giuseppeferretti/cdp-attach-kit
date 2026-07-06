"""Tests for cross-iframe element resolution, against local HTML fixtures."""
from __future__ import annotations

import asyncio

import pytest

from cdp_attach_kit import (
    ElementNotFoundError,
    dismiss_popup,
    element_visible,
    find_in_frames,
    text_present,
)
from tests.conftest import chromium_page


def test_find_in_frames_resolves_deeply_nested_frame(http_server, chromium_available):
    async def scenario():
        async with chromium_page() as page:
            await page.goto(f"{http_server}/nested.html")
            ctx = await find_in_frames(page, "#deep-btn", timeout_ms=10_000)
            assert ctx is not page, "button lives two iframes deep, not on the page"
            assert await ctx.locator("#deep-btn").count() == 1

    asyncio.run(scenario())


def test_find_in_frames_require_visible_skips_ghost_elements(
    http_server, chromium_available
):
    async def scenario():
        async with chromium_page() as page:
            await page.goto(f"{http_server}/nested.html")
            # #dup exists hidden on the page AND visible in the inner frame.
            ghost_ctx = await find_in_frames(page, "#dup", timeout_ms=10_000)
            assert ghost_ctx is page, "without require_visible the page wins"
            visible_ctx = await find_in_frames(
                page, "#dup", timeout_ms=10_000, require_visible=True
            )
            assert visible_ctx is not page
            assert await visible_ctx.locator("#dup").first.is_visible()

    asyncio.run(scenario())


def test_find_in_frames_raises_typed_error_when_absent(
    http_server, chromium_available
):
    async def scenario():
        async with chromium_page() as page:
            await page.goto(f"{http_server}/nested.html")
            with pytest.raises(ElementNotFoundError):
                await find_in_frames(page, "#does-not-exist", timeout_ms=800)

    asyncio.run(scenario())


def test_element_visible(http_server, chromium_available):
    async def scenario():
        async with chromium_page() as page:
            await page.goto(f"{http_server}/nested.html")
            assert await element_visible(page, "#deep-btn", timeout_ms=10_000)
            assert not await element_visible(page, "#nope", timeout_ms=800)

    asyncio.run(scenario())


def test_text_present(http_server, chromium_available):
    async def scenario():
        async with chromium_page() as page:
            await page.goto(f"{http_server}/nested.html")
            found = await text_present(
                page, ["no-such-text", "COMPLETED"], timeout_ms=5_000
            )
            assert found == "COMPLETED"  # case-insensitive, original term returned
            assert await text_present(page, ["absent-term"], timeout_ms=800) is None

    asyncio.run(scenario())


def test_dismiss_popup(http_server, chromium_available):
    async def scenario():
        async with chromium_page() as page:
            await page.goto(f"{http_server}/popup.html")
            assert await dismiss_popup(page, timeout_ms=5_000) is True
            assert not await page.locator("#popup").is_visible()

            await page.goto(f"{http_server}/nested.html")
            assert await dismiss_popup(page, timeout_ms=600) is False

    asyncio.run(scenario())
