# cdp-attach-kit

> Attach Playwright to the user's **already-logged-in** browser via CDP and automate legacy web apps that have no API: resilient multi-strategy clicks, cross-iframe traversal, retry policies, AJAX-aware waits.

[![CI](https://github.com/giuseppeferretti/cdp-attach-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/giuseppeferretti/cdp-attach-kit/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

---

## 🇺🇸 English

### Why

Some of the most valuable automation targets are **legacy web apps with no API**: ERP screens from the 2000s, intranet tools, vendor portals. They hide behind SSO/2FA, render through nested iframes, wire buttons to inline `onclick` handlers, and update the DOM through untracked AJAX bursts. A vanilla `playwright.launch()` script fails at the first login wall — and keeps failing every time a click lands on an invisible overlay.

`cdp-attach-kit` takes the approach that survives production: **don't launch a browser — attach to the one the user already logged into**, via the Chrome DevTools Protocol. The human does SSO/2FA once; every unattended run after that rides the live session. Around that core, the kit packages the resilience patterns that made real unattended batches finish:

### Features

- **Attach, don't launch** — scan a configurable port range for a CDP endpoint (or auto-launch Chrome/Edge/Brave on a dedicated debug profile), open a new tab, and on exit close *only that tab*. The user's browser and session keep running.
- **Cross-iframe resolution** — `find_in_frames()` polls the live frame tree until it finds the frame that actually holds your selector, tolerating frames that detach mid-scan and skipping "ghost" frames that still hold stale DOM (`require_visible=True`).
- **Multi-strategy clicks** — `click()` chains `normal → force → JS` so overlays, late layout shifts and inline-`onclick` buttons don't kill the run. Strategies are configurable per call.
- **AJAX-aware waits** — `wait_for_ajax()` (network idle + settle) and `fill_autocomplete()` (fill → wait for the AJAX binding → Tab to commit), the way a human operates these fields.
- **Retry with an escape hatch** — `@retry(no_retry=(...,))` re-raises immediately on non-transient errors and on anything *after an irreversible action*, so a retry can never duplicate a submission.
- **Watchdog for unattended runs** — `with_watchdog()` enforces a total time budget (SLA) plus an inactivity limit, raising typed exceptions (`OperationTimeout`, `InactivityTimeout`) your orchestrator can route on.
- **Typed errors throughout** — decide what to retry, abort or escalate without parsing message strings.

### Install

```bash
pip install cdp-attach-kit
python -m playwright install chromium   # only needed for the Playwright driver/tests
```

Start your browser once with a debug port and log in by hand:

```bash
google-chrome --remote-debugging-port=9222   # or msedge / brave
```

### Quickstart

```python
import asyncio
from cdp_attach_kit import attach, retry, with_watchdog

@retry(attempts=3, delay=2.0, no_retry=(ValueError,))
async def operate(ab):
    await ab.page.goto("https://intranet.example.com/legacy-app")

    # Legacy ids with dots need CSS escaping; the kit resolves the right
    # iframe automatically and clicks with 3 fallback strategies.
    await ab.click("#menu\\.reports")
    await ab.wait_for_ajax()

    await ab.fill_autocomplete("#form\\.customerCode", "ACME-042")
    await ab.click("#form\\.saveButton")
    assert await ab.text_present(["saved successfully"], timeout_ms=5_000)

async def main():
    async with attach() as ab:                      # scans ports 9222-9232
        await with_watchdog(operate(ab), total_s=300, idle_s=15)

asyncio.run(main())
```

Lower-level functions (`find_in_frames`, `click`, `js_submit`, `wait_for_ajax`, `fill_text`, `dismiss_popup`, …) are also importable directly and take any Playwright `Page`/`Frame` — see [`examples/quickstart.py`](examples/quickstart.py).

### How it works

```mermaid
flowchart LR
    subgraph attach["1 · Attach"]
        A[Scan CDP ports<br/>9222-9232] -->|found| B[connect_over_cdp]
        A -->|none + auto_launch| L[Launch Chrome/Edge/Brave<br/>on debug profile] --> B
        B --> C[New tab in the<br/>user's session]
    end
    subgraph resolve["2 · Resolve"]
        C --> D[find_in_frames<br/>poll live frame tree]
        D --> E[Frame that really<br/>holds the selector]
    end
    subgraph act["3 · Act"]
        E --> F[click: normal → force → JS]
        F --> G[wait_for_ajax /<br/>fill_autocomplete]
        G --> H{OK?}
        H -->|transient error| F
        H -->|done| I[Close only the<br/>automation tab]
    end
```

### Real-world results

The patterns in this kit were extracted from a production automation suite operating a **construction-industry ERP** with no usable API:

- **295/300 records** processed in a single unattended batch (the 5 misses were data issues, flagged for human review — not automation failures);
- **~4 s per record** in bulk operations that took a human operator over a minute each;
- SSO + 2FA login done **once by a human**, then days of unattended runs attached to the same session.

Full case study at [portfolio.iterlabs.com.br](https://portfolio.iterlabs.com.br).

### Testing

The test suite runs against **local HTML fixtures** (nested iframes, overlay-blocked buttons, simulated AJAX autocomplete) served by `http.server`, plus a real attach round-trip against a Playwright-launched chromium with a CDP port. If chromium is not installed, browser tests skip gracefully:

```bash
pip install -e ".[dev]"
python -m playwright install chromium
pytest
```

---

## 🇧🇷 Português

### Por quê

Apps web legados sem API — telas de ERP, intranets, portais — escondem-se atrás de SSO/2FA, renderizam em iframes aninhados e atualizam o DOM por rajadas de AJAX. Em vez de lançar um navegador e brigar com o login, o `cdp-attach-kit` **anexa o Playwright ao navegador que o usuário já deixou logado**, via Chrome DevTools Protocol: o humano faz SSO/2FA uma vez; as execuções não assistidas pegam carona na sessão viva.

### Destaques

- **Attach, não launch** — varre portas CDP configuráveis (ou auto-lança Chrome/Edge/Brave em perfil de debug dedicado); ao final fecha **só a aba** da automação.
- **Resolução cross-iframe** — `find_in_frames()` encontra o frame que realmente contém o seletor, tolerando frames que se desanexam no meio da varredura e ignorando frames "fantasma" (`require_visible=True`).
- **Clique em 3 estratégias** — `click()` encadeia `normal → force → JS` contra overlays e botões com `onclick` inline.
- **Esperas cientes de AJAX** — `wait_for_ajax()` e `fill_autocomplete()` (preenche, espera o binding AJAX, Tab para confirmar).
- **Retry com trava** — `@retry(no_retry=...)` nunca retenta após uma ação irreversível (nada de lançamentos duplicados).
- **Watchdog** — `with_watchdog()` impõe SLA total + limite de inatividade, com exceções tipadas.

### Instalação e uso

```bash
pip install cdp-attach-kit
google-chrome --remote-debugging-port=9222   # logar uma vez, manualmente
```

```python
from cdp_attach_kit import attach

async with attach() as ab:
    await ab.page.goto("https://intranet.example.com/app")
    await ab.click("#menu\\.relatorios")
```

### Resultados em produção

Padrões extraídos de uma suíte de automação em produção sobre um ERP da construção civil: **295/300 registros** num único lote não assistido, **~4 s por registro** em operações em massa, login SSO+2FA feito uma única vez por um humano. Case completo em [portfolio.iterlabs.com.br](https://portfolio.iterlabs.com.br).

---

*Built with AI-assisted development; designed, verified, and operated by [Giuseppe Ferretti](https://github.com/giuseppeferretti).*
