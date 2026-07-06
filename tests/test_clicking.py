"""Tests for the multi-strategy click, against local HTML fixtures."""
from __future__ import annotations

import asyncio

import pytest

from cdp_attach_kit import click, find_in_frames, js_submit
from tests.conftest import chromium_page


def test_click_normal_strategy_inside_nested_iframe(http_server, chromium_available):
    async def scenario():
        async with chromium_page() as page:
            await page.goto(f"{http_server}/nested.html")
            ctx = await find_in_frames(page, "#deep-btn", timeout_ms=10_000)
            strategy = await click(ctx, "#deep-btn", timeout_ms=5_000)
            assert strategy == "normal"
            assert await ctx.locator("#status").inner_text() == "clicked"

    asyncio.run(scenario())


def test_click_falls_back_to_force_when_overlay_intercepts(
    http_server, chromium_available
):
    async def scenario():
        async with chromium_page() as page:
            await page.goto(f"{http_server}/blocked.html")
            # The normal click times out against the transparent overlay
            # (actionability hit-test fails); force skips hit-testing and
            # dispatches without raising, so the chain settles on "force".
            strategy = await click(page, "#target", timeout_ms=2_000)
            assert strategy == "force"

    asyncio.run(scenario())


def test_click_fallback_chain_reaches_js(http_server, chromium_available):
    async def scenario():
        async with chromium_page() as page:
            await page.goto(f"{http_server}/blocked.html")
            # Skip "force" to prove the chain walks strategies in order and
            # the JS strategy actually reaches the intercepted button.
            strategy = await click(
                page, "#target", timeout_ms=1_500, strategies=("normal", "js")
            )
            assert strategy == "js"
            assert await page.locator("#status").inner_text() == "clicked"

    asyncio.run(scenario())


def test_click_js_only_strategy(http_server, chromium_available):
    async def scenario():
        async with chromium_page() as page:
            await page.goto(f"{http_server}/blocked.html")
            strategy = await click(
                page, "#target", timeout_ms=2_000, strategies=("js",)
            )
            assert strategy == "js"
            assert await page.locator("#status").inner_text() == "clicked"

    asyncio.run(scenario())


def test_click_rejects_unknown_strategy():
    async def scenario():
        with pytest.raises(ValueError):
            await click(None, "#x", strategies=("teleport",))
        with pytest.raises(ValueError):
            await click(None, "#x", strategies=())

    asyncio.run(scenario())


def test_js_submit_reports_what_ran(http_server, chromium_available):
    async def scenario():
        async with chromium_page() as page:
            await page.goto(f"{http_server}/blocked.html")
            result = await js_submit(page, "#target", timeout_ms=5_000)
            assert result["onclickRan"] is True
            assert result["submitted"] is False  # button is not inside a form
            assert result["errors"] == []
            assert await page.locator("#status").inner_text() == "clicked"

    asyncio.run(scenario())
