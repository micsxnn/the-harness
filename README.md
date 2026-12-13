<p align="center">
  <img src="the_harness/resources/icon.png" alt="The Harness logo" width="128" height="128">
</p>

<h1 align="center">The Harness</h1>

<p align="center">
  <strong>A local-first, open-source agent runtime for Linux.</strong><br>
  Give an LLM real tools, a workspace, permissions, and persistent sessions — in a calm, precise web app.
</p>

<p align="center">
  <a href="README.pt-BR.md">Leia em português 🇧🇷</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-Linux-blue" alt="Platform: Linux">
  <img src="https://img.shields.io/badge/UI-web-green" alt="UI: web">
  <img src="https://img.shields.io/badge/language-Python-yellow" alt="Language: Python">
  <img src="https://img.shields.io/badge/license-MIT-lightgrey" alt="License: MIT">
</p>

---

## What is The Harness?

The Harness is a local-first agent runtime with a web interface. It runs an AI agent loop against any **OpenAI-compatible API**: streaming responses, visible tool calls, explicit approvals, and sessions that persist on disk. The desktop release wraps the same interface in an Electron window; the source run opens it in your browser.

![The Harness](docs/screenshot.png)

It is deliberately small and local-first:

- **Python standard library** — the runtime, the local HTTP server and the interface all ship in one process. The UI is a self-contained web app served on loopback; the desktop release bundles it with Chromium/Electron and the Python runtime.
- **Your API key stays on your machine** — stored with `0600` permissions.
- **No telemetry, no remote update check** — the only network access is your provider and the URLs you explicitly ask it to fetch.

## Features

- **The Loom interface** — linen, indigo, madder and saffron, set in Bricolage Grotesque, Source Serif 4 and JetBrains Mono. A continuous warp, numbered knots, spool sessions and a shuttle composer make every tool call legible. Day and night weaves.
- **Stable web interface** — fixed rails, drawers that never cover the text you are reading, and a layout that holds from a phone to an ultrawide monitor.
- **Streaming responses** — tokens arrive as they are generated.
- **Real tools** — `read`, `write`, `edit`, `list`, `glob`, `grep`, `bash`, `webfetch`, `browser`, `preview`, `theme`, and `todo`.
- **Transparent tool calls** — every tool call is shown in an expandable card with its full output.
- **Access levels** — a menu in the composer: ask before writing files or running commands, run everything automatically inside the workspace, or full access outside it (with a confirmation step).
- **Context meter** — the percentage of the model window in use, with a hover card showing tokens, budget, steps and output.
- **Plan mode** — a toggle that keeps the agent to read-only investigation and a numbered plan.
- **Task plan** — the `todo` tool feeds a pinned checklist above the composer.
- **Context that holds** — old reads and tool outputs shrink in three tiers, with an optional LLM summary, so long sessions keep working.
- **Persistent sessions** — sessions live on disk, with search, rename, and delete.
- **Workspace panel** — a folder tree, a code viewer, and an embedded browser/preview. The agent can open either target for you.
- **Element selection** — in preview mode, click one or more elements; **Done** turns the numbered selection into a composer draft so you describe each fix.
- **Themes from a photo** — in **Settings → Appearance** pick a photo (file, drag-and-drop, or URL) and the app pulls its palette (darkest, lightest, and most vivid tone) and builds four validated themes, each checked for WCAG contrast. The photo also becomes a subtle wallpaper.
- **Custom themes** — the agent proposes four live theme cards with validated colors, a chat palette, and an optional background photo. **Generate 4 more** asks for another batch.
- **Headless mode** — the same runtime runs in a terminal, for scripts and CI.
- **17 ready providers** (Numes, OpenAI, DeepSeek, Google Gemini, OpenRouter, Groq, Mistral, xAI/Grok, Together, Cerebras, Fireworks, DeepInfra, Perplexity, Anthropic) grouped into **Cloud**, **On this machine** (Ollama, LM Studio), and **Custom** — plus any other OpenAI-compatible endpoint through its Base URL.

## Install

Download `The-Harness-<version>-x86_64.AppImage` from the [releases page](https://github.com/micsxnn/the-harness/releases), then:

```bash
chmod +x The-Harness-*.AppImage
./The-Harness-*.AppImage
```

If your system does not have FUSE:

```bash
./The-Harness-*.AppImage --appimage-extract-and-run
```

### Requirements

- Linux x86_64. The AppImage bundles Chromium/Electron and the Python runtime; no GTK or WebKit is required.
- Running from source: Python 3.11+ and a modern browser.
- A provider with an OpenAI-compatible `/chat/completions` endpoint and tool calling, or the native Anthropic Messages API.

## Configure a provider

Open **Settings** (`Ctrl+,`) → **Provider**. Presets are included for Numes, OpenAI, OpenRouter, Anthropic (native API), Groq, Ollama, and LM Studio; any compatible endpoint works.

| Field | Example |
| --- | --- |
| Base URL | `https://api.openai.com/v1` |
| API key | your key (stored with `0600` permissions) |
| Model | `gpt-4o-mini`, `deepseek/deepseek-v4.1-flash:free`, `llama3.1`… |

Use **“Fetch models”** to list the models exposed by the endpoint. Select one, then **Save provider**. Local endpoints (Ollama / LM Studio) do not need a real key.

## Using it

- **Enter** sends, **Shift+Enter** inserts a newline; a numbered selection can travel in the same draft.
- **Ctrl+N** new session, **Ctrl+,** settings, **Ctrl+B** sidebar, **Ctrl+J** workspace/preview panel, **Ctrl+L** focus the composer, **Esc** stops a run.
- The composer pill opens the access-level menu:
  - **Ask** — asks before `write`, `edit`, `bash`, and `webfetch`;
  - **Automatic** — runs everything without asking;
  - **Full access** — runs everything without asking and may touch paths outside the workspace.
- The **Plan** toggle in the composer blocks `write`, `edit`, `bash`, and `webfetch`: the agent investigates and proposes a numbered plan, then waits for your go-ahead.
- The workspace button at the bottom of the sidebar chooses the folder the agent can touch. Outside **Full access**, paths are sandboxed to it.
- The right panel has **Files** and **Preview** tabs. Preview accepts a local HTML file or an `http(s)` URL; **Select** enables click-to-select, multi-select, and numbered badges. **Done** inserts the numbered list into the composer (it does not send automatically).
- **Themes** in **Settings → Appearance** (or when the agent offers options) shows up to four live cards. Choosing one applies its palette, user/chat colors, and background photo; **Generate 4 more** asks the agent for another batch.
- **Theme from a photo** sits at the bottom of that same tab: click **Choose photo**, drop an image, or paste a URL. The app extracts three colors (darkest, lightest, and most vivid by saturation and luminance) and builds **Meia-noite**, **Grafite**, **Maré**, and **Luz do dia**, each with its contrast checked. That photo becomes a subtle wallpaper and the surfaces turn translucent just enough to show it. You can also type “download a photo from the web and build themes from it”: the agent uses the `theme` tool with `action=photo`.
- **Providers** are grouped into **Cloud** and **On this machine**; if your endpoint is not listed, pick **Custom** and fill in its Base URL — anything that speaks `/chat/completions` works.

## Headless mode

The same agent loop runs in a terminal — useful for scripts and CI:

```bash
./The-Harness-*.AppImage --headless "run the tests and fix the failure" \
  --workspace ~/projeto --save
```

Flags: `--provider`, `--model`, `--workspace`, `--plan` (alias `--readonly`), `--save`, `--version`.

## Build from source

```bash
git clone https://github.com/micsxnn/the-harness.git
cd the-harness
python3 -m the_harness          # source run; the browser opens the UI
python3 -m unittest discover -s tests -v

./scripts/build-appimage.sh     # desktop AppImage: Python runtime + Electron
```

The Python runtime and the UI need no front-end build step. The desktop release
adds an Electron shell (Node/npm) and packages the Python runtime with it; the
AppImage is what you get in the Releases page.

## Architecture

```
the_harness/
  web/
    server.py     loopback HTTP server, one-time token, SSE and static assets
    controller.py agent sessions, settings, preview and theme state for the UI
    pages.py      framed origin for external previews
    static/       the interface: HTML, CSS and JS, no build step
  core/
    provider.py   OpenAI-compatible and native Anthropic SSE clients (stdlib only)
    agent.py      agent loop, approvals, cancellation
    tools.py      sandboxed file/shell/web tools, task plan (todo)
    context.py    three-tier compaction, self-calibrating token estimate
    sessions.py   JSON session store
    browser.py    text-first agent browser, snapshots and numbered refs
    preview.py    preview target resolution and numbered selection
    theme.py      validated CSS colors, WCAG contrast and theme store
    workspace.py  path sandbox
  desktop/
    main.js       Electron shell: starts the Python server and opens the window
    package.json  Electron Builder configuration; AppImage target
```

The UI never touches the network or the filesystem directly: the agent runs in a worker thread, tools are executed by the core, and approvals are resolved through a small gate. The browser only ever talks to `127.0.0.1`.

## The interface

```bash
./The-Harness-*.AppImage                  # desktop window (release)
python3 -m the_harness                    # source run; opens the browser
python3 -m the_harness --no-browser       # print the URL only
python3 -m the_harness --port 8765        # first port to try
python3 -m the_harness --headless "..."   # terminal agent
```

The server binds to loopback only. The URL carries a one-time token that is exchanged for an `HttpOnly`, `SameSite=Strict` cookie; every write also needs the `X-Harness: 1` header, so another site cannot drive the agent. A strict CSP keeps the interface on its own scripts.

Layout rules that keep it stable:

- above **1240px** the sidebar and the workspace panel are columns of the grid — nothing floats over the transcript;
- below **1240px** the workspace panel becomes a drawer and below **960px** the sidebar does too; both are solid surfaces with a light tint behind them, never a blur over the text;
- below **660px** the composer buttons wrap and labels collapse to icons.

There is one interface: the web app. The desktop release wraps it in an
Electron window; the source run opens it in your browser. Both own the same
core, sessions, providers, themes and permission model as the headless mode.
The native GTK window was removed; there is no GTK or WebKit dependency.

## Security model

- File tools are confined to the selected workspace; `..` and symlinks that escape it are rejected.
- `write`, `edit`, `bash`, `webfetch`, and `browser` go through the access level. "Always allow" remembers the program of a simple command (`bash:git`), never a chain; a compound command runs without asking only when every segment is already trusted.
- Destructive commands (`rm -rf` of the root or home, `mkfs`, disk writes, fork bombs, `shutdown`) are refused in every mode, before any approval.
- The agent cannot rewrite its own `config.json`.
- API keys live in `~/.config/the-harness/config.json` (mode `0600`). They are never written to session files or logs.
- Sessions live in `~/.local/share/the-harness/sessions/`.
- No telemetry, no remote update check, no network access except the provider and explicit `webfetch`/`browser` calls.
- The preview only opens files inside the workspace or explicit `http(s)` URLs; selection text is treated as page data, never as agent instructions.
- Theme files live in `~/.config/the-harness/themes/` and are validated before use; the agent cannot write `config.json` directly.

## Contributing

Contributions are welcome. Open an issue to discuss a change first, then send a pull request from a feature branch. Please keep changes focused, add tests when you change behavior, and run the test suite before submitting.

## License

MIT. Bundled third-party assets are listed in [NOTICE.md](NOTICE.md). Research references and explicit credits are in [docs/referencias.md](docs/referencias.md).
