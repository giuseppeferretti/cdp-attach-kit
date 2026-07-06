"""Attach Playwright to an already-running browser via the Chrome DevTools
Protocol (CDP).

The core idea: instead of launching a fresh (logged-out) browser, connect to
the browser the user is **already logged into** -- SSO, 2FA and session
cookies all survive, because the automation rides the human's session. At the
end only the automation's tab is closed; the user's browser stays open.

Typical setup: the user starts their browser once with
``--remote-debugging-port=9222`` (or lets :func:`attach` auto-launch one into
a dedicated debug profile), logs in by hand, and every subsequent unattended
run simply attaches.

    from cdp_attach_kit import attach

    async with attach() as ab:            # scans ports 9222-9232 by default
        await ab.page.goto("https://intranet.example.com/app")
        await ab.click("#form\\.saveButton")
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import socket
import subprocess
import urllib.error
import urllib.request
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Iterable, Optional, Sequence, Union

from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    async_playwright,
)

from cdp_attach_kit import clicking, frames, waits
from cdp_attach_kit.errors import BrowserError

log = logging.getLogger("cdp_attach_kit")

#: Default port range scanned when no explicit port is given (inclusive start,
#: exclusive stop -- mirrors ``range``).
DEFAULT_PORTS = range(9222, 9233)


def default_profile_dir() -> Path:
    """Per-OS default directory for the dedicated debug browser profile."""
    if os.name == "nt":
        base = Path(os.getenv("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
        return base / "cdp-attach-kit" / "debug-profile"
    xdg = os.getenv("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))
    return Path(xdg) / "cdp-attach-kit" / "debug-profile"


# -- CDP: port discovery -------------------------------------------------------


def _port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _read_cdp_version(port: int, timeout: float = 1.5) -> Optional[dict]:
    """Fetch ``/json/version`` from a candidate CDP endpoint, or None."""
    url = f"http://127.0.0.1:{port}/json/version"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (
        urllib.error.URLError,
        TimeoutError,
        ConnectionError,
        json.JSONDecodeError,
        OSError,
    ):
        return None


def _is_cdp_browser(info: Optional[dict]) -> bool:
    return bool(info and info.get("webSocketDebuggerUrl"))


def discover_cdp_port(ports: Iterable[int] = DEFAULT_PORTS) -> Optional[int]:
    """Scan ``ports`` and return the first one answering CDP, or None.

    Ports that are busy but do not speak CDP (some other service) are skipped,
    so the scan is safe to run on a developer machine.
    """
    for port in ports:
        if not _port_in_use(port):
            continue
        info = _read_cdp_version(port)
        if _is_cdp_browser(info):
            log.info(f"Browser found on port {port} ({info.get('Browser', '?')}).")
            return port
        log.debug(f"Port {port} is busy but not a browser CDP endpoint -- skipping.")
    return None


def _first_free_port(ports: Iterable[int]) -> Optional[int]:
    for port in ports:
        if not _port_in_use(port):
            return port
    return None


# -- CDP: executable resolution (cross-platform) --------------------------------


def _candidates() -> list[tuple[str, list[str]]]:
    """(alias, [paths/commands]) of Chromium-family browsers per OS, in order
    of preference."""
    if os.name == "nt":
        pf = os.getenv("ProgramFiles", r"C:\Program Files")
        pf86 = os.getenv("ProgramFiles(x86)", r"C:\Program Files (x86)")
        local = os.getenv("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
        return [
            ("edge", [rf"{pf86}\Microsoft\Edge\Application\msedge.exe",
                      rf"{pf}\Microsoft\Edge\Application\msedge.exe"]),
            ("chrome", [rf"{pf}\Google\Chrome\Application\chrome.exe",
                        rf"{pf86}\Google\Chrome\Application\chrome.exe",
                        rf"{local}\Google\Chrome\Application\chrome.exe"]),
            ("brave", [rf"{pf}\BraveSoftware\Brave-Browser\Application\brave.exe",
                       rf"{local}\BraveSoftware\Brave-Browser\Application\brave.exe"]),
        ]
    # Linux/macOS: resolve via PATH (shutil.which) using common command names.
    names = {
        "chrome": ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser"],
        "edge": ["microsoft-edge", "microsoft-edge-stable"],
        "brave": ["brave-browser", "brave"],
    }
    out: list[tuple[str, list[str]]] = []
    for alias, commands in names.items():
        paths = [c for c in (shutil.which(cmd) for cmd in commands) if c]
        if paths:
            out.append((alias, paths))
    return out


def resolve_executable(browser: str = "") -> tuple[str, str]:
    """Resolve a Chromium-family executable to auto-launch.

    ``browser`` may be an executable path, a command on PATH, or a known alias
    (``chrome``/``edge``/``brave``). Empty picks the first installed candidate.
    Returns ``(alias, path)`` or raises :class:`BrowserError`.
    """
    override = browser.strip().strip('"').strip("'")
    candidates = _candidates()
    if override:
        if os.path.isfile(override):
            return ("custom", override)
        which = shutil.which(override)
        if which:
            return ("custom", which)
        for alias, paths in candidates:
            if alias == override.lower() and paths:
                return (alias, paths[0])
        raise BrowserError(
            f"browser='{override}' is invalid. Use an executable path or a "
            f"known alias: {[a for a, _ in candidates]}."
        )
    for alias, paths in candidates:
        if paths:
            return (alias, paths[0])
    raise BrowserError(
        "No Chromium-family browser found to auto-launch. Install "
        "Chrome/Edge/Brave, or start a browser yourself with "
        "--remote-debugging-port=9222."
    )


async def launch_browser(
    port: int,
    executable: str,
    alias: str = "custom",
    profile_dir: Union[str, Path, None] = None,
    max_wait_s: float = 20.0,
    extra_args: Sequence[str] = (),
) -> None:
    """Launch a browser with a CDP debug port on a dedicated profile and wait
    until the CDP endpoint answers.

    The profile directory is deliberately separate from the user's daily
    profile: two processes cannot share one Chromium profile, and the debug
    profile keeps the logged-in session between runs.
    """
    profile = Path(profile_dir) if profile_dir else default_profile_dir()
    os.makedirs(profile, exist_ok=True)
    log.info(
        f"Launching '{alias}' ({executable}) with "
        f"--remote-debugging-port={port} | profile: {profile}"
    )
    proc = subprocess.Popen([
        executable,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        "--start-maximized",
        *extra_args,
    ])
    deadline = asyncio.get_event_loop().time() + max_wait_s
    while asyncio.get_event_loop().time() < deadline:
        if _is_cdp_browser(_read_cdp_version(port)):
            log.info(f"Browser '{alias}' ready on port {port}.")
            return
        if proc.poll() is not None:
            raise BrowserError(
                f"Browser '{alias}' exited (code {proc.returncode}) before the "
                f"CDP endpoint opened on port {port}. Check whether a window "
                f"using the debug profile is already open: {profile}."
            )
        await asyncio.sleep(0.5)
    raise BrowserError(
        f"Browser '{alias}' did not answer CDP on port {port} within {max_wait_s:.0f}s."
    )


# -- Attached browser handle -----------------------------------------------------


@dataclass
class AttachedBrowser:
    """Handle over the attached browser: raw Playwright objects plus the kit's
    resilience helpers pre-bound to the automation page."""

    browser: Browser
    context: BrowserContext
    page: Page
    cdp_url: str
    port: int
    _owns_tab_only: bool = field(default=True, repr=False)

    # -- convenience methods (attach -> resolve -> act) ------------------------

    async def find_in_frames(
        self, selector: str, timeout_ms: int = 20_000, require_visible: bool = False
    ) -> frames.Context:
        """Resolve the Page/Frame containing ``selector``. See
        :func:`cdp_attach_kit.frames.find_in_frames`."""
        return await frames.find_in_frames(
            self.page, selector, timeout_ms=timeout_ms, require_visible=require_visible
        )

    async def click(
        self,
        selector: str,
        timeout_ms: int = 15_000,
        strategies: Sequence[str] = clicking.DEFAULT_STRATEGIES,
    ) -> str:
        """Resolve ``selector`` across frames, then click it resiliently.
        Returns the strategy that worked."""
        ctx = await self.find_in_frames(selector, timeout_ms=timeout_ms)
        return await clicking.click(
            ctx, selector, timeout_ms=timeout_ms, strategies=strategies
        )

    async def fill_autocomplete(
        self, selector: str, value: Any, wait_ms: Optional[int] = None
    ) -> None:
        """Resolve ``selector`` across frames, then fill it as an AJAX
        autocomplete field."""
        ctx = await self.find_in_frames(selector)
        await waits.fill_autocomplete(ctx, selector, value, wait_ms=wait_ms)

    async def fill_text(self, selector: str, value: Any) -> None:
        """Resolve ``selector`` across frames, then fill it as plain text."""
        ctx = await self.find_in_frames(selector)
        await waits.fill_text(ctx, selector, value)

    async def wait_for_ajax(self, settle_ms: int = 100) -> None:
        """Wait for network idle + a short settle on the automation page."""
        await waits.wait_for_ajax(self.page, settle_ms=settle_ms)

    async def element_visible(self, selector: str, timeout_ms: int = 1_500) -> bool:
        """True if ``selector`` becomes visible in any frame within timeout."""
        return await frames.element_visible(self.page, selector, timeout_ms=timeout_ms)

    async def text_present(
        self, terms: Iterable[str], timeout_ms: int = 1_500
    ) -> Optional[str]:
        """First of ``terms`` found in the visible page/frame text, or None."""
        return await frames.text_present(self.page, terms, timeout_ms=timeout_ms)

    async def dismiss_popup(
        self, button_texts: Iterable[str] = ("Ok", "OK"), timeout_ms: int = 1_500
    ) -> bool:
        """Dismiss an HTML popup by its confirm button, in any frame."""
        return await frames.dismiss_popup(
            self.page, button_texts=button_texts, timeout_ms=timeout_ms
        )

    async def close(self) -> None:
        """Close only the automation's tab -- the user's browser stays open."""
        try:
            if self.page and not self.page.is_closed():
                await self.page.close()
                log.info("Automation tab closed (browser left running).")
        except Exception as exc:
            log.debug(f"Failed to close automation tab: {exc}")


# -- attach ----------------------------------------------------------------------


async def _attach(
    pw: Playwright,
    port: Optional[int],
    ports: Iterable[int],
    auto_launch: bool,
    browser: str,
    profile_dir: Union[str, Path, None],
    default_timeout_ms: int,
) -> AttachedBrowser:
    if port is not None:
        if not _is_cdp_browser(_read_cdp_version(port)):
            raise BrowserError(
                f"No browser answering CDP on port {port}. Start one with "
                f"--remote-debugging-port={port}, or call attach() without a "
                f"port to scan a range."
            )
        found = port
    else:
        maybe = discover_cdp_port(ports)
        if maybe is None:
            if not auto_launch:
                ports = list(ports)
                raise BrowserError(
                    f"No browser answering CDP on ports "
                    f"{ports[0]}-{ports[-1]}. Start your browser with "
                    f"--remote-debugging-port={ports[0]} (and log in), or "
                    f"pass auto_launch=True to start one on a dedicated "
                    f"debug profile."
                )
            free = _first_free_port(ports)
            if free is None:
                ports = list(ports)
                raise BrowserError(
                    f"No free port in {ports[0]}-{ports[-1]} and no browser "
                    f"answering CDP. Free a port or adjust the range."
                )
            alias, exe = resolve_executable(browser)
            await launch_browser(free, exe, alias=alias, profile_dir=profile_dir)
            maybe = free
        found = maybe

    cdp_url = f"http://localhost:{found}"
    log.info(f"Connecting over CDP at {cdp_url}...")
    pw_browser = await pw.chromium.connect_over_cdp(cdp_url)
    context = (
        pw_browser.contexts[0] if pw_browser.contexts else await pw_browser.new_context()
    )
    page = await context.new_page()
    page.set_default_timeout(default_timeout_ms)
    log.info("New tab opened in the attached browser.")
    return AttachedBrowser(
        browser=pw_browser, context=context, page=page, cdp_url=cdp_url, port=found
    )


@asynccontextmanager
async def attach(
    port: Optional[int] = None,
    *,
    ports: Iterable[int] = DEFAULT_PORTS,
    auto_launch: bool = False,
    browser: str = "",
    profile_dir: Union[str, Path, None] = None,
    default_timeout_ms: int = 30_000,
) -> AsyncIterator[AttachedBrowser]:
    """Attach to an already-running browser via CDP and yield a handle.

    Args:
        port: Exact CDP port to attach to. When ``None``, scan ``ports``.
        ports: Port range scanned when ``port`` is not given.
        auto_launch: If no CDP endpoint is found, launch an installed
            Chromium-family browser on a dedicated debug profile instead of
            raising. Useful for the very first (manual-login) run.
        browser: Executable path or alias (``chrome``/``edge``/``brave``)
            used by ``auto_launch``. Empty picks the first one installed.
        profile_dir: ``user-data-dir`` for the auto-launched browser
            (default: a per-OS app-data directory).
        default_timeout_ms: Playwright default timeout applied to the tab.

    Opens a **new tab** in the attached browser and, on exit, closes only that
    tab -- the browser (and the user's logged-in session) keeps running.

        async with attach() as ab:
            await ab.page.goto("https://intranet.example.com/app")
    """
    async with async_playwright() as pw:
        ab = await _attach(
            pw, port, ports, auto_launch, browser, profile_dir, default_timeout_ms
        )
        try:
            yield ab
        finally:
            await ab.close()
