"""Tests for AJAX-aware waits and fill helpers, against local HTML fixtures."""
from __future__ import annotations

import asyncio

from cdp_attach_kit import fill_autocomplete, fill_text, select_option, wait_for_ajax
from tests.conftest import chromium_page


def test_wait_for_ajax_settles_past_late_content(http_server, chromium_available):
    async def scenario():
        async with chromium_page() as page:
            await page.goto(f"{http_server}/late.html")
            # The fixture adds #late-node ~200ms after load via a timer.
            await wait_for_ajax(page, settle_ms=400)
            assert await page.locator("#late-node").count() == 1

    asyncio.run(scenario())


def test_fill_autocomplete_waits_for_binding_and_commits_on_tab(
    http_server, chromium_available
):
    async def scenario():
        async with chromium_page() as page:
            await page.goto(f"{http_server}/autocomplete.html")
            # The fixture binds the suggestion ~150ms after typing and commits
            # it on blur -- the wait must cover the AJAX-like delay.
            await fill_autocomplete(page, "#ac", "acme", wait_ms=400)
            assert await page.locator("#committed").inner_text() == "ACME"
            assert await page.locator("#suggestion").inner_text() == "ACME"

    asyncio.run(scenario())


def test_fill_text(http_server, chromium_available):
    async def scenario():
        async with chromium_page() as page:
            await page.goto(f"{http_server}/autocomplete.html")
            await fill_text(page, "#next", "hello world")
            assert await page.locator("#next").input_value() == "hello world"

    asyncio.run(scenario())


def test_select_option(http_server, chromium_available):
    async def scenario():
        async with chromium_page() as page:
            await page.goto(f"{http_server}/autocomplete.html")
            await select_option(page, "#sel", "b")
            assert await page.locator("#sel").input_value() == "b"

    asyncio.run(scenario())
