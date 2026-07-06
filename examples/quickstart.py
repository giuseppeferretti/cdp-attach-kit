"""cdp-attach-kit quickstart.

Scenario: automate a legacy intranet app that has no API and sits behind
SSO/2FA. Instead of fighting the login, you ride the session the user
already opened:

  1. The user starts their browser ONCE with a CDP debug port, e.g.:

         google-chrome --remote-debugging-port=9222

     (or let ``attach(auto_launch=True)`` start one on a dedicated debug
     profile) and logs into the app by hand -- SSO, 2FA, everything.

  2. Every unattended run then simply ATTACHES to that browser. The session
     cookies are already there; no credentials touch the automation.

Run:  python examples/quickstart.py
"""
import asyncio

from cdp_attach_kit import attach, retry, with_watchdog


# Retry flaky steps -- but never past an irreversible action: anything listed
# in ``no_retry`` is raised immediately instead of retried, so a failure
# *after* a successful "Save" cannot duplicate a submission.
@retry(attempts=3, delay=2.0, no_retry=(ValueError,))
async def open_report_screen(ab) -> None:
    """Navigate to the app and open a screen buried in nested iframes."""
    # A new tab in the user's logged-in browser: no login code whatsoever.
    await ab.page.goto("https://intranet.example.com/legacy-app")

    # Legacy apps often use ids with dots (id="menu.reports"), which CSS
    # requires escaping. ab.click() resolves the right frame across the whole
    # frame tree, then clicks with 3 fallback strategies (normal->force->JS).
    await ab.click("#menu\\.reports")

    # Wait for the AJAX burst that legacy screens fire after navigation.
    await ab.wait_for_ajax(settle_ms=200)


async def fill_form(ab) -> None:
    """Fill a form the way the app expects a human to."""
    # Autocomplete fields fire an AJAX lookup: fill, wait for the binding,
    # then Tab to commit -- exactly like a user would.
    await ab.fill_autocomplete("#form\\.customerCode", "ACME-042", wait_ms=300)

    # Plain text field (best-effort focus, then fill).
    await ab.fill_text("#form\\.description", "Monthly reconciliation")

    # Submit resiliently and confirm the app acknowledged it.
    await ab.click("#form\\.saveButton")
    confirmation = await ab.text_present(
        ["saved successfully", "record created"], timeout_ms=5_000
    )
    print(f"App confirmation: {confirmation!r}")

    # Legacy apps love HTML popups -- dismiss an OK dialog if one shows up.
    await ab.dismiss_popup(button_texts=("OK", "Ok", "Close"))


async def main() -> None:
    # attach() scans ports 9222-9232 for a browser with CDP enabled and opens
    # a new tab in it. On exit only that tab is closed -- the user's browser
    # (and logged-in session) keeps running.
    async with attach() as ab:
        # The watchdog guards unattended runs: abort if the whole operation
        # exceeds 5 minutes (SLA) OR if 15s pass without any browser action
        # (stuck agent). Both raise typed exceptions you can route on.
        await with_watchdog(run(ab), total_s=300, idle_s=15)


async def run(ab) -> None:
    await open_report_screen(ab)
    await fill_form(ab)


if __name__ == "__main__":
    asyncio.run(main())
