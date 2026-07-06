"""Operation watchdog: total time budget (SLA) + inactivity detection.

Policy:
  - **SLA**: the operation must not run longer than ``total_s`` -- if it does,
    it is cancelled and :class:`~cdp_attach_kit.errors.OperationTimeout` is
    raised.
  - **Inactivity**: if ``idle_s`` seconds pass without ANY browser action
    (every public helper in this kit calls :func:`mark_activity`), the
    operation is considered stuck and is aborted with
    :class:`~cdp_attach_kit.errors.InactivityTimeout`.

Use it around the *operation* phase of an automation (form filling, screen
navigation), not around phases that legitimately idle (e.g. waiting for a
human to complete an SSO login) -- give those their own, larger budget.

    from cdp_attach_kit import with_watchdog

    result = await with_watchdog(my_operation(), total_s=300, idle_s=10)

On abort the wrapped coroutine is cancelled and the typed exception is raised
so the caller can record the outcome, notify, and release any external locks.
"""
from __future__ import annotations

import asyncio
import logging
import time
from contextlib import suppress
from typing import Any, Awaitable

from cdp_attach_kit.errors import InactivityTimeout, OperationTimeout

log = logging.getLogger("cdp_attach_kit")


# -- Activity signal (consumed by the inactivity watchdog) ---------------------
# Every public action helper in the kit "punches the clock" when it starts.
_last_activity: float = time.monotonic()


def mark_activity() -> None:
    """Record that a browser action just happened (monotonic clock)."""
    global _last_activity
    _last_activity = time.monotonic()


def last_activity() -> float:
    """Monotonic instant of the last recorded action."""
    return _last_activity


async def with_watchdog(
    coro: Awaitable[Any],
    *,
    total_s: float = 300.0,
    idle_s: float = 10.0,
    poll_s: float = 1.0,
) -> Any:
    """Run ``coro`` under the total SLA and the inactivity watchdog.

    Returns the coroutine's result. If a limit is exceeded the coroutine is
    cancelled and :class:`OperationTimeout` / :class:`InactivityTimeout` is
    raised. Regular exceptions from the coroutine propagate untouched.
    """
    mark_activity()  # reset the inactivity window at the start
    task: asyncio.Future = asyncio.ensure_future(coro)
    started = time.monotonic()
    reason: Exception | None = None

    async def _sentinel() -> None:
        nonlocal reason
        while not task.done():
            await asyncio.sleep(poll_s)
            if task.done():
                return
            now = time.monotonic()
            if now - started > total_s:
                reason = OperationTimeout(
                    f"Operation exceeded its {total_s:.0f}s budget -- aborting."
                )
            elif now - last_activity() > idle_s:
                reason = InactivityTimeout(
                    f"No browser activity for more than {idle_s:.0f}s -- "
                    "operation is probably stuck; aborting."
                )
            else:
                continue
            task.cancel()
            return

    sentinel = asyncio.ensure_future(_sentinel())
    try:
        return await task
    except asyncio.CancelledError:
        if reason is not None:
            log.warning(f"Watchdog aborted the operation: {reason}")
            raise reason
        raise  # cancellation came from outside; propagate
    finally:
        sentinel.cancel()
        with suppress(asyncio.CancelledError):
            await sentinel
