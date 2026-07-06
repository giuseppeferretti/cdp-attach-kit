"""Resilient clicking for legacy web apps.

Legacy UIs routinely defeat a plain ``locator.click()``: invisible overlays,
elements moved by late layout, buttons whose behaviour lives entirely in an
inline ``onclick`` + ``form.submit()``. :func:`click` chains up to three
strategies -- normal -> force -> JS -- and :func:`js_submit` drives inline
form-submit buttons directly through the DOM.
"""
from __future__ import annotations

import logging
from typing import Sequence

from cdp_attach_kit.frames import Context
from cdp_attach_kit.watchdog import mark_activity

log = logging.getLogger("cdp_attach_kit")

#: Default click strategy chain, tried in order.
DEFAULT_STRATEGIES: tuple[str, ...] = ("normal", "force", "js")

_JS_CLICK = """
el => {
    try { if (typeof el.onclick === 'function') el.onclick(); } catch(e) {}
    if (el.form && (el.type === 'submit' || el.type === 'image')) {
        el.form.submit();
    } else {
        el.click();
    }
}
"""


async def click(
    ctx: Context,
    selector: str,
    timeout_ms: int = 15_000,
    strategies: Sequence[str] = DEFAULT_STRATEGIES,
) -> str:
    """Resilient click: tries each strategy in order and returns the one that
    worked.

    Strategies:
      - ``"normal"``: regular Playwright click (actionability checks on).
      - ``"force"``:  ``click(force=True)`` -- skips hit-testing, useful when a
        transparent overlay intercepts pointer events.
      - ``"js"``:     evaluates a DOM-level click: runs the inline ``onclick``
        handler if present, submits the owning form for submit/image inputs,
        otherwise calls ``el.click()``.

    Raises the last strategy's exception if every strategy fails, or
    ``ValueError`` for an unknown strategy name.
    """
    unknown = [s for s in strategies if s not in ("normal", "force", "js")]
    if unknown or not strategies:
        raise ValueError(
            f"Unknown click strategies {unknown}; expected a non-empty subset "
            f"of {list(DEFAULT_STRATEGIES)}."
        )

    mark_activity()
    element = ctx.locator(selector).first
    await element.wait_for(state="visible", timeout=timeout_ms)

    try:
        await element.scroll_into_view_if_needed(timeout=3_000)
    except Exception:
        pass

    last_error: Exception | None = None
    for strategy in strategies:
        try:
            if strategy == "normal":
                await element.click(timeout=timeout_ms)
            elif strategy == "force":
                await element.click(timeout=timeout_ms, force=True)
            else:  # "js"
                await element.evaluate(_JS_CLICK)
            if strategy != "normal":
                log.info(f"click strategy '{strategy}' worked on '{selector}'")
            return strategy
        except Exception as exc:
            last_error = exc
            log.warning(f"click strategy '{strategy}' failed on '{selector}': {exc}")

    assert last_error is not None
    raise last_error


async def js_submit(
    ctx: Context, selector: str, timeout_ms: int = 15_000
) -> dict:
    """Submit a form via JS (inline ``onclick`` + ``form.submit()``).

    For legacy save/submit buttons whose behaviour is wired inline and does
    not respond reliably to synthetic pointer events. Returns a small report
    dict: ``{"onclickRan": bool, "submitted": bool, "errors": [str, ...]}``.
    """
    mark_activity()
    element = ctx.locator(selector).first
    await element.wait_for(state="visible", timeout=timeout_ms)
    try:
        await element.scroll_into_view_if_needed(timeout=3_000)
    except Exception:
        pass
    result = await element.evaluate(
        """
        el => {
            let onclickRan = false, submitted = false, errors = [];
            try { if (typeof el.onclick === 'function') { el.onclick(); onclickRan = true; } }
            catch(e) { errors.push('onclick: ' + e.message); }
            try {
                if (el.form) { el.form.submit(); submitted = true; }
                else { el.click(); }
            } catch(e) { errors.push('submit: ' + e.message); }
            return { onclickRan, submitted, errors };
        }
        """
    )
    log.debug(f"js_submit result: {result}")
    if result.get("errors"):
        log.warning(f"js_submit errors: {result['errors']}")
    return result
