# Design notes

**Intent.** A local-first agent runtime that feels like a working loom: the
conversation is cloth, each tool call is a knot, sessions are spools, and the
composer is the shuttle. The interface should be unmistakable, calm to use and
never a dashboard of cards.

**Platform.** Web. A Python standard-library server serves the interface on
loopback. The desktop release wraps it in an Electron window; the browser is
still a first-class way to run it. No GTK, no WebKit runtime, no front-end build
step.

**World — O Tear.** Raw linen, deep indigo, madder and saffron. A continuous
warp runs down the transcript; numbered knots sit on it. The sidebar is a rack
of spools; the composer is an indigo shuttle with a saffron thread. The official
The Harness logo is the brand seal, not a substitute glyph.

## Colour

| Role | Day weave | Night weave |
| --- | --- | --- |
| linen / window | `#E2E3D9` | `#14172B` |
| indigo / chrome, sidebar | `#1B1F3B` | `#0E1122` |
| pattern panel | `#E6D8BC` | `#1D2240` |
| surface | `#F5EFE2` | `#1A1E38` |
| surface-2 | `#E7DEC9` | `#232847` |
| field | `#F8F2E5` | `#171B33` |
| ink / text | `#1C1812` | `#F1E7D4` |
| muted | `#584737` | `#A99C86` |
| muted-2 | `#5F4D39` | `#8D816E` |
| border | `#D2C6AE` | `#30365A` |
| border-strong | `#B6A78C` | `#485079` |
| madder / accent | `#A63A2B` | `#E0604A` |
| accent ink | `#FFF6E9` | `#1A0C08` |
| saffron / thread | `#D99A2B` | `#E8B54C` |
| teal / success | `#245C55` | `#63C7B8` |
| plum | `#5B2A4E` | `#B06A9E` |
| danger | `#A3261D` | `#FF7A70` |

Contrast: text 13.7:1, muted 6.8:1, muted-2 5.7:1, madder 5.0:1,
accent-ink 6.0:1, indigo text 13.5:1, saffron on indigo 6.6:1, teal on pattern
5.5:1. The night palette passes the same AA floor.

## Typography

- **Display:** Bricolage Grotesque 700 for the hero, 600 for titles, 500 for
  session names. Tight tracking, max 70px.
- **Reading:** Source Serif 4, 17.5px/1.75 in the transcript; 16.5px in notes
  and the composer. Measure 72ch.
- **Interface:** Archivo 400/500 for controls and labels.
- **Apparatus:** JetBrains Mono for code, paths, counters and tabular figures.
- All four faces are self-hosted from `/static/fonts` (SIL OFL 1.1).

## Shell and layout

- 1440×900: 268px spool rack · fluid transcript (72ch + 64px warp) · 420px
  pattern panel. 64px running head; the composer is fixed to the bottom.
- The composer sheet starts at the same measure as the transcript: its 64px
  left margin is the warp margin.
- 1240px: the pattern panel becomes a solid drawer with a 16% indigo veil.
  Below 960px the spool rack is a drawer too; below 660px the composer wraps and
  the warp margin narrows to 40px.
- No horizontal scroll at 1440, 1000, 800, 375px. The empty state fits its first
  viewport within 7px at 1440×900 and 11px at 375×812; the remainder scrolls.

## The signature — the warp

- A 24px wide saffron **warp** runs from the first entry to the last, drawn as
  four SVG-masked threads.
- Every message, tool, notice and approval gets a **numbered knot**: a 24px
  silk disc with a 1.5px dye ring. Knots cycle madder → saffron → teal → plum.
- Sessions are **spools**: a 12px wound circle with the same dye cycle; the
  active spool carries a saffron outer ring.
- The composer carries a saffron thread and a **shuttle** diamond that sweeps
  across it while the agent runs.
- The empty state is a **loom plate**: five warp threads, three weft lines and a
  shuttle moving through them, plus the official logo seal.

## Components

- **Sidebar:** indigo rack, official logo seal, dashed "Nova sessão" spool,
  search as a thread line, sessions as spool rows, workspace chip and local
  status in small caps.
- **Transcript:** user messages are indigo patches stitched with a saffron
  dashed border; assistant text is Source Serif on linen. Tool cards are teal
  tinted blocks with a mono header, printed state and a dark indigo code slab.
  Approval cards are madder proof cards with printed decisions.
- **Composer:** indigo shuttle, serif input in silk, access pill, plan toggle,
  graduated context ruler, madder send action. The access menu is a standard
  anchored list with a confirmation for full access.
- **Pattern panel:** a saffron-tinted sheet with Files and Preview tabs, a
  keyed tree with saffron indent threads, a code slab and an isolated preview
  iframe.
- **Settings:** a pattern book with an indigo section rail, ruled fields and a
  provider directory. Theme cards are fabric swatches; the photo flow is kept.
- **Modals:** linen plates with an 8px radius, an indigo section rail in
  settings, and no decorative eyebrow. The scrim is a 50% indigo veil.

## Motion

One grammar: the warp is still; the knots appear with the content; the shuttle
sweeps while the agent runs (240ms draw, 2.4s sweep); drawers move in 200ms;
hover/focus in 120–160ms. The streaming cursor is a saffron block. Open tool
cards and scroll position survive streaming re-renders. `prefers-reduced-motion`
stops the shuttle and the sweep.

## Browser surfaces

Selection is madder on linen; the caret is madder; scrollbars are thin and
linen-toned; links use a 3px underline offset; focus is a 2px madder outline with
3px offset; numerals are tabular. The light/night toggle is in the running head;
agent and photo themes override tokens and compute readable ink for the accent,
code and indigo surfaces.

## Non-goals

Multi-window editing, plugin marketplaces, cloud sync, accounts, telemetry, a
built-in model. The Harness is a runtime, not a platform.
