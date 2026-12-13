# Design notes

**Intent.** A local-first agent runtime that feels like a well-set technical
edition, not a dashboard. The interface should disappear behind the
conversation while making every tool call, state and permission legible.

**Platform.** Web. A Python standard-library server serves the UI on loopback
and the browser is the window. There is no GTK, Electron or front-end build
step. The native GTK window was removed in 0.3.0.

**World — Edição Técnica.** Cool paper, graphite ink and one cobalt rule. A
keyed margin, hairline rules, square detents and a live running rule make the
agent's work read like an apparatus, not a chat toy. The serif is reserved for
reading; structure, display and controls are Archivo.

## Colour

A cool neutral scale plus one cobalt signal. Red and amber are semantic only:
danger/approval and warning. No cream, no glass, no gradient glow.

| Role | Light | Night |
| --- | --- | --- |
| window | `#E9EDF1` | `#0D1117` |
| chrome | `#F1F4F7` | `#121820` |
| sidebar | `#E1E6EB` | `#0F151C` |
| surface | `#F4F6F8` | `#141B23` |
| surface-2 | `#E1E6EB` | `#1A222C` |
| surface-3 | `#D5DCE3` | `#222B36` |
| field | `#FAFBFC` | `#111820` |
| code | `#0E1319` | `#080C11` |
| text | `#101418` | `#E8EEF5` |
| muted | `#4E5862` | `#A3AFBC` |
| muted-2 | `#5D6771` | `#8B98A6` |
| border | `#C7CFD7` | `#29323D` |
| border-strong | `#AAB4BE` | `#3C4855` |
| accent | `#1D4ED8` | `#6EA8FF` |
| accent ink | `#FFFFFF` | `#08111F` |
| danger | `#B42318` | `#FF7B72` |
| ok | `#147A4B` | `#5DD39E` |
| warn | `#8A5A00` | `#E3B341` |

Contrast: body 15.7:1, muted 6.2:1, muted-2 4.9:1, accent 5.7:1, accent-ink
6.7:1 on light; all pairs pass WCAG AA in the night edition too.

## Typography

- **Reading:** Source Serif 4, 17px/1.72 in the transcript, 16px in user notes
  and the composer. Measure 72ch.
- **Interface/display:** Archivo, 600 for titles, 500 for session titles and
  the empty-state heading, 400 for body UI. Display max 62px, tracking -0.04em.
- **Apparatus:** JetBrains Mono, 11–12.5px for code, paths, counters, keys and
  tabular figures. Tabular numerals everywhere.
- Fonts are self-hosted from `/static/fonts` (SIL OFL 1.1).

## Shell and layout

- 1440×900: 244px session index · fluid transcript (72ch + 52px key margin) ·
  408px apparatus. 56px running head; composer fixed to the bottom.
- The composer is a sheet with a 76px left margin, so its text starts on the
  same measure as the transcript.
- 1240px: the apparatus becomes a solid drawer with a 16% tinted scrim (no
  blur over text). 960px: the session index becomes a drawer too. 660px: the
  composer wraps, labels collapse to icons and the key margin shrinks to 30px.
- No horizontal scroll at 1440, 1160, 800, 660 or 375px.

## The ruling engine

The signature is drawn, not decorative:

- the keyed margin numbers every message and tool entry along a continuous
  hairline rail;
- the active session carries a filled cobalt square;
- tool state is a printed mark, not a badge: a square plus small caps;
- focus is a 2px cobalt outline with 3px offset;
- the context meter is a graduated ruler, not a progress ring;
- while the agent runs, a cobalt rule draws across the composer and a square
  detent sweeps along it; on completion the sweep stops.

## Components

- **Sessions:** a keyed index. Numbers in mono, titles in Archivo 500, model and
  time in small caps; active row gets a paper surface, a hairline border and a
  cobalt detent. Rename/delete appear on hover and focus.
- **Transcript:** user messages are framed notes; agent messages are serif
  text. Tool calls are `details` blocks with a mono header, a state mark and
  full input/output on the dark code slab. Approval cards use the danger border
  and printed decision buttons.
- **Composer:** paper sheet, serif input, access pill, plan toggle, context
  ruler, square send action. The access menu is a standard anchored list with
  three levels and a confirmation for full access.
- **Apparatus:** Files and Preview tabs, a keyed tree with hairline indent
  guides, a code slab and an isolated preview iframe. Element selection uses
  the cobalt overlay and numbered square badges.
- **Settings:** a two-column manual (section rail + page) with ruled fields and
  a provider directory. Theme cards show the validated palette; the photo flow
  stays available.
- **Modals:** solid paper plates with a full border, 0 radius, a serif body and
  no decorative eyebrow. The scrim is a tint, never a blur.

## Motion

One grammar: rules draw in 240ms `cubic-bezier(.2,.8,.2,1)`, drawers move in
200ms, hover/focus in 120–160ms. The streaming cursor is a blinking cobalt
block. No entrance animation replays on every streaming delta; open tool cards
and their scroll state survive re-renders. `prefers-reduced-motion` removes all
of it.

## Browser surfaces

Selection is cobalt on paper; the caret is cobalt; scrollbars are thin and
paper-toned; underlines use a 3px offset; focus rings are visible; numerals are
tabular. The theme toggle offers the light technical edition and the night
edition; agent/photo themes override the tokens and compute readable ink for
the accent and code surfaces.

## Non-goals

Multi-window editing, plugin marketplaces, cloud sync, accounts, telemetry, a
built-in model. The Harness is a runtime, not a platform.
