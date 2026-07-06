"""AJAX-aware waits and form-filling helpers for legacy apps.

Legacy apps rarely expose clean "ready" signals: autocomplete fields fire an
AJAX request behind the scenes, and pages settle through a burst of late
requests. These helpers encode the waits that made unattended runs reliable
in production.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from playwright.async_api import Page, TimeoutError as PWTimeout

from cdp_attach_kit.frames import Context
from cdp_attach_kit.watchdog import mark_activity

log = logging.getLogger("cdp_attach_kit")

#: Default wait (ms) for the AJAX round-trip of autocomplete fields.
#: Override per call via ``wait_ms``.
AUTOCOMPLETE_WAIT_MS = 250


async def wait_for_ajax(page: Page, settle_ms: int = 100) -> None:
    """Wait for in-flight network traffic to go idle, then a short settle.

    Tries ``networkidle`` for up to 2s -- legacy apps with long-polling never
    reach it, so a miss is tolerated and logged instead of raised -- then
    waits ``settle_ms`` extra for DOM updates scheduled by timers.
    """
    mark_activity()
    try:
        await page.wait_for_load_state("networkidle", timeout=2_000)
    except PWTimeout:
        log.debug("networkidle did not settle within 2s -- proceeding anyway")
    await page.wait_for_timeout(settle_ms)


async def fill_autocomplete(
    ctx: Context,
    selector: str,
    value: Any,
    wait_ms: Optional[int] = None,
) -> None:
    """Fill an AJAX autocomplete field: click, clear, type, wait, Tab.

    The wait gives the app time to fetch and bind the suggestion; the Tab
    commits the selection the same way a human would.
    """
    mark_activity()
    wait = wait_ms if wait_ms is not None else AUTOCOMPLETE_WAIT_MS
    field = ctx.locator(selector).first
    await field.click()
    await field.fill("")
    await field.fill(str(value))
    await ctx.wait_for_timeout(wait)
    await field.press("Tab")


async def fill_text(ctx: Context, selector: str, value: Any) -> None:
    """Fill a plain text field (no AJAX). The click is best-effort (focus
    only) -- ``fill()`` already focuses/waits; this avoids hanging on a field
    that is mid-transition (e.g. during an SSO redirect)."""
    mark_activity()
    field = ctx.locator(selector).first
    try:
        await field.click(timeout=3_000)
    except Exception:
        pass
    await field.fill("")
    await field.fill(str(value))


async def select_option(ctx: Context, selector: str, value: str) -> None:
    """Select an ``<option>`` by value in a ``<select>`` element."""
    mark_activity()
    await ctx.locator(selector).first.select_option(value=value)
