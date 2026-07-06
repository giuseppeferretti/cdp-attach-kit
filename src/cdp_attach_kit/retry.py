"""Async retry decorator, ported from production automation code."""
from __future__ import annotations

import asyncio
import functools
import logging
from typing import Awaitable, Callable, TypeVar

log = logging.getLogger("cdp_attach_kit")

T = TypeVar("T")


def retry(
    attempts: int = 3,
    delay: float = 2.0,
    no_retry: tuple = (),
) -> Callable[[Callable[..., Awaitable[T]]], Callable[..., Awaitable[T]]]:
    """Async decorator: try up to N times and re-raise the last attempt's error.

    Exceptions listed in ``no_retry`` are re-raised immediately (no retry).
    Use it for non-transient errors (e.g. a ``ValueError`` from a business
    rule) and -- above all -- for failures AFTER an irreversible action (e.g.
    after clicking "Save" in the target app), so the retry does not duplicate
    a submission.
    """

    def decorator(func: Callable[..., Awaitable[T]]) -> Callable[..., Awaitable[T]]:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs) -> T:
            last_error: BaseException | None = None
            for attempt in range(1, attempts + 1):
                try:
                    return await func(*args, **kwargs)
                except no_retry:
                    raise
                except Exception as exc:  # noqa: BLE001 -- re-raised below
                    last_error = exc
                    log.warning(
                        f"[{func.__name__}] attempt {attempt}/{attempts} failed: {exc}"
                    )
                    if attempt < attempts:
                        await asyncio.sleep(delay)
            assert last_error is not None
            raise last_error

        return wrapper

    return decorator
