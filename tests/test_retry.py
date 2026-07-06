"""Tests for the async retry decorator (no browser required)."""
from __future__ import annotations

import asyncio

import pytest

from cdp_attach_kit import retry


def test_retry_succeeds_after_transient_failures():
    calls = {"n": 0}

    @retry(attempts=3, delay=0)
    async def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("transient")
        return "ok"

    assert asyncio.run(flaky()) == "ok"
    assert calls["n"] == 3


def test_retry_reraises_last_error_when_exhausted():
    calls = {"n": 0}

    @retry(attempts=2, delay=0)
    async def always_fails():
        calls["n"] += 1
        raise RuntimeError(f"boom {calls['n']}")

    with pytest.raises(RuntimeError, match="boom 2"):
        asyncio.run(always_fails())
    assert calls["n"] == 2


def test_retry_no_retry_exceptions_raise_immediately():
    calls = {"n": 0}

    @retry(attempts=5, delay=0, no_retry=(ValueError,))
    async def business_rule_violation():
        calls["n"] += 1
        raise ValueError("irreversible: do not retry")

    with pytest.raises(ValueError):
        asyncio.run(business_rule_violation())
    assert calls["n"] == 1


def test_retry_passes_args_and_preserves_metadata():
    @retry(attempts=2, delay=0)
    async def add(a, b):
        """docstring survives"""
        return a + b

    assert asyncio.run(add(2, 3)) == 5
    assert add.__name__ == "add"
    assert add.__doc__ == "docstring survives"
