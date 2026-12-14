# Design notes — native window

**Intent.** A local-first agent runtime that looks and behaves like a first-class
Linux app. The window is the product: sessions on the left, the conversation in
the middle, the workspace on the right, and one accent that marks what is live.
It should feel calm at 2 a.m. and never look like a web page in a frame.

**Platform.** GTK4 + libadwaita through PyGObject. The default entry point is the
native window; `--web` still opens the loopback interface and `--headless` runs
the same runtime in a terminal. There is no Electron, no bundled font and no
bundled icon.

**Dark only.** `ThemeManager.apply()` forces `Adw.ColorScheme.FORCE_DARK` on the
`Adw.StyleManager`. There is no light mode, no “follow system” and no toggle.
Contrast is designed once, against the Adwaita dark surfaces, and does not have
to survive a second palette.

**System icons.** Every glyph is a freedesktop symbolic name resolved from the
user’s icon theme. `icons.py` falls back to `image-missing-symbolic` when a name
is absent, so a missing icon degrades to a visible placeholder instead of an
empty box. No PNGs, no icon fonts, no emoji as icons.

## Shell

```
Adw.ApplicationWindow
└─ Adw.ToolbarView                      top bar = Gtk.HeaderBar
   └─ Adw.OverlaySplitView  (sidebar)   280–320px, collapsible
      └─ Adw.OverlaySplitView (workspace) 340–420px, collapsible
         ├─ chat + composer              the transcript measure
         └─ workspace panel              Files · Preview
```

- **Header bar** — the official logo and app name, then new session, workspace
  toggle, theme, settings and the overflow menu. Two rows when space is tight;
  libadwaita handles the collapse.
- **Sidebar** — search, new session, a list of sessions with relative time and a
  message count, then the workspace pill and the local runtime status. Rename
  and delete live in a per-row menu.
- **Transcript** — an empty state with the logo and a one-line explanation, then
  user bubbles, assistant markdown, tool cards, approval cards, notices and
  errors. Streaming keeps the scroll anchored unless the user scrolls away.
- **Composer** — a framed multi-line prompt with a send/stop button, an access
  pill (approve · automatic · full access), a plan toggle and a context meter
  that opens a detail card.
- **Workspace** — Files and Preview tabs. Files is a directory tree plus a code
  view with a path header. Preview is a URL bar, back/forward/reload, a WebKit
  view when available, and a Select mode that turns clicked elements into a
  numbered draft.
- **Settings** — `Adw.PreferencesDialog` with General, Providers and Appearance
  pages: workspace, access level, max steps, provider form with Fetch models,
  theme cards, photo-to-theme and reset.
- **Dialogs** — `Adw.AlertDialog` for destructive confirmations, `Adw.AboutDialog`
  for About, a small `Gtk.Window` + `Gtk.HeaderBar` for text prompts.

## Surfaces and colour

Everything inherits the Adwaita dark palette; the app CSS never hardcodes a
background. The only app-owned colour is the theme accent, applied as
`@accent_bg_color` / `@accent_color`, plus an optional wallpaper layered behind
the transcript.

| Role | Token | Use |
| --- | --- | --- |
| window | `@window_bg_color` | header, transcript |
| sidebar | `@sidebar_bg_color` | session rail |
| card | `@card_bg_color` | tool cards, code blocks, panels |
| field | `@view_bg_color` | composer, entries, preview URL |
| border | `@borders` | separators, frames |
| accent | `@accent_bg_color` | send, selected session, active tab |
| success / warning / error | `@success_color`, `@warning_color`, `@error_color` | tool state, approvals, errors |
| muted text | `alpha(@window_fg_color, .52–.62)` | timestamps, hints, paths |

Custom themes are a **palette overlay**, not a re-skin: they change the accent
and the user bubble, and optionally add a photo wallpaper behind the transcript
at low opacity. Widgets, borders and typography remain Adwaita, so a theme can
never make the app unreadable.

## Type

Adwaita’s default stack — Cantarell or the desktop’s UI font — with the system
monospace for code, paths and counters. Sizes stay within libadwaita’s scale:

- title-1 for the empty state, title-3 for panel titles;
- body for assistant text at a 72ch measure;
- caption for timestamps, tool state, hints and badges;
- monospace at 0.92em inside code cards and the preview URL.

No bundled fonts. Weight and spacing carry hierarchy: 700 for the brand and the
active session, 600 for titles, 400 for body.

## Shape and spacing

- 12px radius on cards and panels, 10px on rows, 999px on pills and badges,
  8px on icon buttons.
- 6px base unit: 6 / 12 / 18 / 24. Page margins 18–24px, card padding 12–14px,
  list rows 7–9px vertical.
- Borders are 1px `@borders`; shadows only on overlay drawers and popovers, as
  libadwaita provides them.

## Motion

libadwaita’s own transitions: 200ms for drawers and dialogs, 150ms for hover and
focus, the spinner while a run is active. No custom animation beyond the
streaming cursor. `prefers-reduced-motion` (GTK’s `gtk-enable-animations`) is
respected because the app never overrides it.

## Interaction

- **Enter** sends, **Shift+Enter** newline; **Ctrl+N** new session, **Ctrl+,**
  settings, **Ctrl+B** sidebar, **Ctrl+J** workspace, **Ctrl+L** composer,
  **Esc** stops a run.
- Every destructive action confirms first. Tool runs show state in place:
  running, done, refused, error.
- Approvals are cards with the command, the reason and explicit Allow / Deny;
  “always allow” remembers a program, never a chain.
- Selection in preview is numbered, visible on the page, and becomes a composer
  draft; it never sends by itself.
- Focus is always visible and follows Adwaita’s focus ring. Icon-only buttons
  carry tooltips and accessible labels.

## Non-goals

Light mode, multi-window editing, plugin marketplaces, cloud sync, accounts,
telemetry, a built-in model, or re-skinning Adwaita into a bespoke visual world.
The Harness is a runtime, not a platform.
