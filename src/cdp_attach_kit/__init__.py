"""cdp-attach-kit -- attach Playwright to the user's already-logged-in browser
via CDP and automate legacy web apps that have no API.

Battle-tested resilience patterns extracted from production RPA code:

- **Attach, don't launch**: connect over the Chrome DevTools Protocol to a
  browser the user already logged into (SSO/2FA survive); close only the
  automation's tab on exit.
- **Cross-iframe resolution**: find the frame that actually holds a selector,
  tolerating frames that detach mid-scan.
- **Multi-strategy clicks**: normal -> force -> JS, for UIs that defeat
  synthetic pointer events.
- **AJAX-aware waits** and autocomplete filling.
- **Retry decorator** with a no-retry escape hatch for irreversible actions.
- **Watchdog**: total time budget + inactivity detection for unattended runs.

Quickstart::

    import asyncio
    from cdp_attach_kit import attach

    async def main():
        async with attach() as ab:                 # scans ports 9222-9232
            await ab.page.goto("https://intranet.example.com/app")
            await ab.click("#menu\\.reports")      # resolves frames, 3-strategy click
            await ab.fill_autocomplete("#form\\.customer", "ACME")
            await ab.wait_for_ajax()

    asyncio.run(main())
"""
from __future__ import annotations

from cdp_attach_kit.browser import (
    DEFAULT_PORTS,
    AttachedBrowser,
    attach,
    discover_cdp_port,
    launch_browser,
    resolve_executable,
)
from cdp_attach_kit.clicking import DEFAULT_STRATEGIES, click, js_submit
from cdp_attach_kit.errors import (
    BrowserError,
    CdpKitError,
    ElementNotFoundError,
    InactivityTimeout,
    OperationAborted,
    OperationTimeout,
)
from cdp_attach_kit.frames import (
    Context,
    dismiss_popup,
    element_visible,
    find_in_frames,
    text_present,
)
from cdp_attach_kit.retry import retry
from cdp_attach_kit.waits import (
    fill_autocomplete,
    fill_text,
    select_option,
    wait_for_ajax,
)
from cdp_attach_kit.watchdog import last_activity, mark_activity, with_watchdog

__version__ = "0.1.0"

__all__ = [
    # browser
    "attach",
    "AttachedBrowser",
    "launch_browser",
    "discover_cdp_port",
    "resolve_executable",
    "DEFAULT_PORTS",
    # clicking
    "click",
    "js_submit",
    "DEFAULT_STRATEGIES",
    # frames
    "Context",
    "find_in_frames",
    "element_visible",
    "text_present",
    "dismiss_popup",
    # waits
    "wait_for_ajax",
    "fill_autocomplete",
    "fill_text",
    "select_option",
    # retry
    "retry",
    # watchdog
    "with_watchdog",
    "mark_activity",
    "last_activity",
    # errors
    "CdpKitError",
    "BrowserError",
    "ElementNotFoundError",
    "OperationAborted",
    "OperationTimeout",
    "InactivityTimeout",
    "__version__",
]
