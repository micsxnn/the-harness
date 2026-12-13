# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Developers and technical Linux users who run AI agents against their own
machines and API keys. They work at a desk, often for long sessions, with code,
a terminal and a browser already open. They want to delegate real work without
giving up control of files, commands or secrets.

## Product Purpose

The Harness runs an agent loop against any OpenAI-compatible endpoint or the
native Anthropic Messages API. It gives the model real tools, a bounded
workspace, explicit approval levels and persistent sessions. Success means the
user can hand over a coding task, watch every tool call, approve what matters
and come back to the work later — without leaving the app or losing trust.

## Positioning

A local-first agent runtime with transparent tool use, an explicit permission
model and sessions that persist on disk. The interface is served by the app
itself over loopback and has no account, telemetry, cloud sync or Electron
shell. A neighboring chat product cannot truthfully copy the combination of
workspace sandbox, per-action approvals and a web UI that owns the whole
runtime.

## Operating Context

- The runtime, HTTP server and interface run in one Python process on the
  user's machine; the browser talks only to `127.0.0.1`.
- Work happens inside a chosen workspace folder. File tools are sandboxed to
  it; full access is a deliberate, confirmed mode.
- `write`, `edit`, `bash`, `webfetch` and `browser` pass through approval
  levels: ask, automatic or full access.
- Sessions, plans and context budgets are part of the daily workflow. The
  workspace panel shows files and a preview of local HTML or explicit
  `http(s)` URLs.
- Provider keys live in `~/.config/the-harness/config.json` with mode `0600`.
  Sessions live in `~/.local/share/the-harness/sessions/`.
- A headless CLI uses the same core for scripts and CI.

## Capabilities and Constraints

- Streaming responses, tool calls with full output, cancellable runs.
- Tools: `read`, `write`, `edit`, `list`, `glob`, `grep`, `bash`, `webfetch`,
  `browser`, `preview`, `theme` and `todo`.
- Access levels, plan mode, context meter and automatic compaction, persistent
  sessions with search/rename/delete, 17 provider presets plus any compatible
  base URL, photo-derived themes with WCAG-checked contrast, local preview and
  numbered element selection.
- Python standard library only for the runtime and server; the interface is
  plain HTML, CSS and JavaScript with no build step.
- The web UI is the only interface. The native GTK4/libadwaita window was
  removed by explicit user decision; no design or behavior may depend on it.
- No telemetry, no remote update check, no network access except the configured
  provider and explicit `webfetch`/`browser` calls.
- The server binds to loopback, uses a one-time token that becomes an
  `HttpOnly`/`SameSite=Strict` cookie, requires `X-Harness: 1` and a coherent
  `Origin` for writes, and serves a strict per-route CSP.

## Brand Commitments

- The name is **The Harness**; the interface copy is Brazilian Portuguese.
- The official **The Harness logo** (`the_harness/resources/icon.svg`) is the
  brand seal and must appear in the app. It is never replaced by a generic glyph.
- The product is calm, private and precise. The interface should disappear
  behind the conversation and make tool use legible and trustworthy.
- The user explicitly asked for a completely new visual world, not a polish of
  the current dark-glass look, and for the most beautiful result achievable.
  The current world is **O Tear** (loom): linen, indigo, madder and saffron.
- The app is fully web. Removing the native UI is authorized and irreversible.

## Evidence on Hand

- Repository docs (`README.md`, `README.pt-BR.md`, `docs/DESIGN.md`,
  `docs/referencias.md`), the full source and a test suite of 172 tests.
- No real customer testimonials, benchmarks or commercial claims exist; future
  work must not fabricate them.

## Product Principles

1. Trust is built by showing the work: every tool call, argument and result is
   legible and reviewable.
2. Local-first is structural, not a slogan: keys, sessions and files stay on
   the user's machine.
3. Calm beats loud. The conversation is the product; chrome earns its place.
4. The user stays in control: approvals are explicit and dangerous modes are
   confirmed.
5. The interface is fast, keyboard-first and honest about state.

## Accessibility & Inclusion

WCAG 2.1 AA contrast for text and controls, visible keyboard focus, 44px
minimum touch targets, semantic landmarks and labels, and respect for
`prefers-reduced-motion`. The layout must work from a 375px phone to an
ultrawide monitor without horizontal scrolling.
