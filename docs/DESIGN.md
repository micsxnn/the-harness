# Design notes

**Intent.** A small agent runtime that feels like a native desktop app, not a
web page in a frame. The interface should disappear behind the conversation
and make tool use legible and trustworthy.

**Platform.** GTK 4 + libadwaita, Python. No Electron: the app is a first-class
Linux citizen, ships as one AppImage, and starts in well under a second.

**Visual language.** macOS-inspired, rendered with GTK CSS: unified toolbar,
traffic lights on the left, a source-list sidebar, 12 px radii, 1 px
separators, Inter for text and JetBrains Mono for code. Light and dark palettes
are generated from a single token table (`ui/theme.py`); the dark palette is
not an inversion but a separately tuned set of surfaces.

**Interaction.** One column of conversation with a 840 px measure. The user
speaks in blue bubbles; the agent answers in plain text. Tool calls become
cards that show the tool, its arguments, status and full output. Permission
requests are inline cards, never modal dialogs, so the transcript keeps the
context of what is being approved.

**Trust.** The workspace is the sandbox. Paths are resolved and rejected if
they leave it. Dangerous tools (`write`, `edit`, `bash`, `webfetch`) obey the
approval mode. Keys are stored `0600`, never in session files. The agent runs
in a worker thread and talks to the UI through a queue, so a slow provider can
be stopped without freezing the window.

**Non-goals.** Multi-window editing, plugin marketplaces, cloud sync, accounts,
telemetry, a built-in model. The Harness is a runtime, not a platform.
