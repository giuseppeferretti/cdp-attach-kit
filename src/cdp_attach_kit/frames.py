"""Cross-iframe element resolution.

Legacy web apps often nest content in (sometimes deeply nested) iframes, and
use element ids containing dots (e.g. ``id="form.issueDate"``, which in CSS
requires escaping: ``r"#form\\.issueDate"``). :func:`find_in_frames` resolves
the Page/Frame that actually contains a selector so the caller never has to
know the frame tree.

Every lookup polls the *live* frame list on each iteration and swallows
per-frame errors: frames in legacy apps detach and reattach while AJAX
navigation is in flight, so a locator call can race a detaching frame and
throw -- the loop simply moves on and retries until the deadline.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Iterable, Optional, Union

from playwright.async_api import Frame, Page

from cdp_attach_kit.errors import ElementNotFoundError
from cdp_attach_kit.watchdog import mark_activity

log = logging.getLogger("cdp_attach_kit")

Context = Union[Page, Frame]
"""A Playwright Page or Frame -- anything with ``locator()``."""


async def _any_visible(ctx: Context, selector: str) -> bool:
    """True if at least one element matching ``selector`` in ``ctx`` is visible."""
    try:
        loc = ctx.locator(selector)
        n = await loc.count()
        for i in range(n):
            if await loc.nth(i).is_visible():
                return True
    except Exception:
        # Frame may have detached mid-check -- treat as "not visible here".
        return False
    return False


async def find_in_frames(
    page: Page,
    selector: str,
    timeout_ms: int = 20_000,
    require_visible: bool = False,
) -> Context:
    """Return the Page or Frame where ``selector`` exists.

    With ``require_visible=True``, prefer frames where at least one matching
    element is *visible* -- this avoids returning "ghost" iframes left over
    from previous interactions that still hold the element in their DOM but
    are no longer rendered.

    Raises :class:`ElementNotFoundError` if nothing matches within the timeout.
    """
    mark_activity()
    deadline = asyncio.get_event_loop().time() + (timeout_ms / 1000)
    last_error: Optional[Exception] = None

    while asyncio.get_event_loop().time() < deadline:
        try:
            if await page.locator(selector).count() > 0:
                if not require_visible or await _any_visible(page, selector):
                    return page
        except Exception as exc:
            last_error = exc

        for frame in page.frames:
            if frame is page.main_frame:
                continue
            try:
                if await frame.locator(selector).count() > 0:
                    if not require_visible or await _any_visible(frame, selector):
                        return frame
            except Exception as exc:
                # Frame detached while we were querying it -- keep scanning.
                last_error = exc
                continue

        mark_activity()  # each poll is real interaction: does not count as idle
        await asyncio.sleep(0.3)

    raise ElementNotFoundError(
        f"Selector not found in any frame after {timeout_ms}ms: {selector} "
        f"(last error: {last_error})"
    )


async def element_visible(
    page: Page, selector: str, timeout_ms: int = 1_500
) -> bool:
    """True if ``selector`` becomes visible (in any frame) within the timeout.

    Non-raising version of :func:`find_in_frames` -- useful for detecting UI
    states (logged-in screen, login form, warning banner) without try/except.
    """
    try:
        await find_in_frames(
            page, selector, timeout_ms=timeout_ms, require_visible=True
        )
        return True
    except ElementNotFoundError:
        return False


async def text_present(
    page: Page, terms: Iterable[str], timeout_ms: int = 1_500
) -> Optional[str]:
    """Return the first term (case-insensitive) found in the visible text of
    the page/frames within the timeout, or ``None``. Useful for detecting
    warning or confirmation messages emitted by the target app.
    """
    mark_activity()
    terms = list(terms)
    targets = [t.lower() for t in terms]
    deadline = asyncio.get_event_loop().time() + timeout_ms / 1000
    while asyncio.get_event_loop().time() < deadline:
        for ctx in [page, *[f for f in page.frames if f is not page.main_frame]]:
            try:
                content = (await ctx.locator("body").inner_text(timeout=1_000)).lower()
            except Exception:
                continue
            for target, original in zip(targets, terms):
                if target in content:
                    return original
        mark_activity()  # each poll is real interaction: does not count as idle
        await asyncio.sleep(0.3)
    return None


async def dismiss_popup(
    page: Page,
    button_texts: Iterable[str] = ("Ok", "OK"),
    timeout_ms: int = 1_500,
) -> bool:
    """Dismiss an HTML popup by clicking its confirm button (in any frame).

    Scans for ``<button>``/``<input>`` elements whose text/value matches one
    of ``button_texts``. Silently returns ``False`` if no popup shows up.
    """
    mark_activity()
    selectors: list[str] = []
    for text in button_texts:
        selectors.append(f"button:has-text('{text}')")
        selectors.append(f"input[value='{text}']")

    deadline = asyncio.get_event_loop().time() + timeout_ms / 1000
    while asyncio.get_event_loop().time() < deadline:
        for sel in selectors:
            try:
                btn = page.locator(sel).first
                if await btn.count() > 0 and await btn.is_visible():
                    await btn.click()
                    log.info(f"HTML popup dismissed: {sel}")
                    return True
            except Exception:
                pass
            for frame in page.frames:
                if frame is page.main_frame:
                    continue
                try:
                    btn = frame.locator(sel).first
                    if await btn.count() > 0 and await btn.is_visible():
                        await btn.click()
                        log.info(f"HTML popup dismissed inside iframe: {sel}")
                        return True
                except Exception:
                    continue
        mark_activity()  # each poll is real interaction: does not count as idle
        await asyncio.sleep(0.2)
    return False
