"""Tests for the operation watchdog (no browser required)."""
from __future__ import annotations

import asyncio

import pytest

from cdp_attach_kit import (
    InactivityTimeout,
    OperationTimeout,
    mark_activity,
    with_watchdog,
)


def test_watchdog_returns_result_of_fast_operation():
    async def op():
        await asyncio.sleep(0.05)
        return 42

    async def main():
        return await with_watchdog(op(), total_s=5, idle_s=5, poll_s=0.05)

    assert asyncio.run(main()) == 42


def test_watchdog_raises_operation_timeout_on_sla():
    async def slow():
        for _ in range(100):
            await asyncio.sleep(0.05)
            mark_activity()  # active, but too slow overall

    async def main():
        await with_watchdog(slow(), total_s=0.3, idle_s=10, poll_s=0.05)

    with pytest.raises(OperationTimeout):
        asyncio.run(main())


def test_watchdog_raises_inactivity_timeout_when_stuck():
    async def stuck():
        await asyncio.sleep(30)  # never marks activity

    async def main():
        await with_watchdog(stuck(), total_s=30, idle_s=0.2, poll_s=0.05)

    with pytest.raises(InactivityTimeout):
        asyncio.run(main())


def test_watchdog_activity_keeps_operation_alive():
    async def active():
        for _ in range(6):
            await asyncio.sleep(0.1)
            mark_activity()
        return "done"

    async def main():
        return await with_watchdog(active(), total_s=10, idle_s=0.4, poll_s=0.05)

    assert asyncio.run(main()) == "done"


def test_watchdog_propagates_regular_exceptions():
    async def broken():
        raise ValueError("app error")

    async def main():
        await with_watchdog(broken(), total_s=5, idle_s=5, poll_s=0.05)

    with pytest.raises(ValueError, match="app error"):
        asyncio.run(main())
