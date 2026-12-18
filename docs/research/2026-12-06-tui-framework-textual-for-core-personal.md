# TUI Framework for Core+Personal — Textual (Rich) with Vizor Parity

**Date:** 2026-12-06
**Status:** Research — not yet a spec, ready to be folded as §12.5 / front-end consolidation spec appendix.
**Authors:** Synthesized from inspected `synlynk/tui.py`, `synlynk/viz*`, `synlynk/uxcore.py`, `synlynk/vizor_daemon.py`, `docs/synlynk-watching-at-work-guide.html`.
**Decision anchors:** Roadmap §12 IA (`Intent → Goals → Agents → Pack Tray → Dispatch → Review → Release → Operate` must be same in TUI keys `1–6`, Vizor tabs, VSCode sidebar), §14 disconnected contract (no network in dispatch).

---

## 1. Question
Which TUI framework should build the **local Core+Personal terminal experience** so it **looks like Vizor and shares Vizor's backend** — not a second data path?

## 2. Options considered

| Framework | Look like Vizor? | Backend share | Effort / risk | Verdict |
|---|---|---|---|---|
| **`curses` (current `synlynk/tui.py`) — stdlib, zero deps** | No — 8 colors, block glyphs, hand-drawn windows. `watching-at-work-guide` shows the ceiling (Fleet 1 / Jobs 2, `a`pprove/`k`ill only). | Yes — reads `uxcore`, but every new Vizor Studio panel (Roadmap drag, Agent charter, Release receipt) must be re-implemented as curses windows. | Zero deps, but every Vizor→TUI parity is hand-built. | **Keep as fallback** for dumb terminals / `ssh` (`synlynk tui --curses`). |
| **Textual (Rich)** | **Yes** — CSS (`tcss`), grid/dock, `DataTable`/`Tree`/`Tabs`/`Sparkline`, truecolor, reacts to same theme JSON as Vizor. | **Yes — native**: `async` workers poll the same Workspace API (`http://localhost:33333/w/<slug>`), `reactive` vars bind to `uxcore` JSON, streams SSE `GET /api/daemon/stream` the same way Vizor does. | One dep (`textual[syntax]` → `rich`), Python 3.10+ (already required). ~200 LOC for Fleet/Jobs parity. | **Primary** — weekly Studios can be built once and rendered in both Textual and Vizor from the same `uxcore` view model. |
| `blessed` / `prompt_toolkit` | Partial — better than curses, still imperative, no CSS engine. | Yes, but no reactive binding — you rebuild it. | Lower deps than Textual, but you re-buy the layout engine. | Only if Rich is refused. |
| `Bubble Tea` (Go) / `Ink` (React) | Best look, but **not Python** — breaks `pipx` one-liner (`pyproject.toml: dependencies=[]` today), forces Go/Node toolchain for local Core. | No — second language/build. | Hostile to install-to-first-merged-PR <15 min. | Only if Synlynk becomes a Go daemon. |

## 3. Shared backend — one state, one API, many renderers

```
state.db + wal_ledger  ← single writer
        ↕
   uxcore.py  (goals→stories→jobs→costs→provenance → Vizor JSON)
        ↕
Workspace API  /api/v1/*  (dispatch, approve, kill, intent capture) — auth via gh_role
   ↕         ↕
 Vizor  ←→  TUI (Textual)   ← same JSON, same polls (daemon 15s, SSE), same approve/kill
```

Design tokens are shared: Vizor's `vizor-theme` (localStorage, CSS vars) → `~/.synlynk/theme.json` (colors, `CYCLE_COLOURS`) → Textual `CSS` (`tcss`) + Rich `Theme`. Change one JSON, both surfaces update.

## 4. Recommendation

*   **Keep CLI as the API** (`dispatch`, `jobs`, `logs`) — permanent parallel track.
*   **`synlynk tui` = Textual App** (default) that **is the terminal Vizor**: same IA `1–6`, same `a`/`k`/`r` flow, same `/api/v1/*` writes (single writer → no drift).
*   **`synlynk tui --curses`** launches today's `tui.py` when `$TERM` is dumb / truecolor unavailable — zero extra code after the port.
*   Both Vizor and Textual import one module — `synlynk/uxcore.py` — and both write only via the Workspace API (`GH_CONFIG_DIR` isolated per role, proven for `qa[bot]` review at `09:15:20Z` on PR #5740).

## 5. Next slice

Port `synlynk/tui.py` Fleet + Jobs to `synlynk/tui_textual.py` (Textual `App` + `DataTable` + `Footer` with `a`/`k`) reading `uxcore` over `http://localhost:33333/w/<slug>` when `vizor_daemon` is up, falling back to direct `uxcore` reads when offline (the §14 disconnected contract). One PR, one theme JSON — proves parity, unblocks Roadmap/Agent Studios as next `Screen`s.

Co-Authored-By: Codex <noreply@openai.com>
