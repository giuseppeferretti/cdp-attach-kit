"""Typed exceptions shared by the toolkit.

Typing the errors lets an orchestrator/agent decide what to retry, what to
abort and what to notify -- without inspecting message strings.
"""
from __future__ import annotations


class CdpKitError(Exception):
    """Base class for every exception raised by this library."""


# -- Browser ------------------------------------------------------------------


class BrowserError(CdpKitError):
    """Failed to attach to / launch / use the browser."""


# -- Element resolution --------------------------------------------------------


class ElementNotFoundError(CdpKitError):
    """The selector was not found in the page or in any of its frames within
    the timeout."""


# -- Operation limits (SLA / watchdog) -----------------------------------------


class OperationAborted(CdpKitError):
    """Base class for aborts caused by an operation limit."""


class OperationTimeout(OperationAborted):
    """The operation exceeded its total time budget (SLA). Abort and clean up."""


class InactivityTimeout(OperationAborted):
    """The operation spent too long without performing any browser action
    (probably stuck) -- abort and clean up."""
