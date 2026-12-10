<p align="center">
  <img src="the_harness/resources/icon.png" alt="The Harness logo" width="128" height="128">
</p>

<h1 align="center">The Harness</h1>

<p align="center">
  <strong>A native, open-source agent runtime for Linux.</strong><br>
  Give an LLM real tools, a workspace, permissions, and persistent sessions — in a calm, fast desktop app.
</p>

<p align="center">
  <a href="README.pt-BR.md">Leia em português 🇧🇷</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-Linux-blue" alt="Platform: Linux">
  <img src="https://img.shields.io/badge/UI-GTK4%20%2B%20libadwaita-green" alt="UI: GTK4 + libadwaita">
  <img src="https://img.shields.io/badge/language-Python-yellow" alt="Language: Python">
  <img src="https://img.shields.io/badge/license-MIT-lightgrey" alt="License: MIT">
</p>

---

## What is The Harness?

The Harness is a desktop application that runs an AI agent loop against any **OpenAI-compatible API**. Instead of a chat box in a browser, you get a real native app: streaming responses, visible tool calls, explicit approvals, and sessions that persist on disk.

It is deliberately small and local-first:

- **Python + GTK4** — no Electron, no bundled browser, no account.
- **Your API key stays on your machine** — stored with `0600` permissions.
- **No telemetry, no remote update check** — the only network access is your provider and the URLs you explicitly ask it to fetch.

![The Harness](docs/screenshot.png)

## Features

- **Streaming responses** — tokens arrive as they are generated.
- **Real tools** — `read`, `write`, `edit`, `list`, `glob`, `grep`, `bash`, `webfetch`, and `todo`.
- **Transparent tool calls** — every tool call is shown in an expandable card with its full output.
- **Access levels** — ask before writing files or running commands, run everything automatically, or allow full access outside the workspace.
- **Plan mode** — a toggle that keeps the agent to read-only investigation and a numbered plan.
- **Task plan** — the `todo` tool feeds a pinned checklist above the composer.
- **Context that holds** — old reads and tool outputs shrink in three tiers, with an optional LLM summary, so long sessions keep working.
- **Persistent sessions** — sessions live on disk, with search, rename, and delete.
- **Headless mode** — the same runtime runs in a terminal, for scripts and CI.
- **Any OpenAI-compatible provider**, plus the native Anthropic Messages API.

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

- Linux x86_64 with a Wayland or X11 session.
- GTK 4 and libadwaita are bundled inside the AppImage.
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

- **Enter** sends, **Shift+Enter** inserts a newline.
- **Ctrl+N** new session, **Ctrl+,** settings, **Ctrl+B** sidebar, **Ctrl+L** focus the composer, **Esc** stops a run.
- **Ctrl+N** new session, **Ctrl+,** settings, **Ctrl+B** sidebar, **Ctrl+L** focus the composer, **Esc** stops a run.
- The composer pill cycles the access level:
  - **Ask** — asks before `write`, `edit`, `bash`, and `webfetch`;
  - **Automatic** — runs everything without asking;
  - **Full access** — runs everything without asking and may touch paths outside the workspace.
- The **Plan** toggle in the composer blocks `write`, `edit`, `bash`, and `webfetch`: the agent investigates and proposes a numbered plan, then waits for your go-ahead.
- The workspace button at the bottom of the sidebar chooses the folder the agent can touch. Outside **Full access**, paths are sandboxed to it.

## Headless mode

The same agent loop runs in a terminal — useful for scripts and CI:

```bash
./The-Harness-*.AppImage --headless "run the tests and fix the failure" \
  --workspace ~/projeto --save
```

Flags: `--provider`, `--model`, `--workspace`, `--plan` (alias `--readonly`), `--save`, `--version`.

## Build from source

```bash
# system packages (Arch/CachyOS names)
sudo pacman -S python-gobject gtk4 libadwaita
# Debian/Ubuntu: python3-gi gir1.2-gtk-4.0 gir1.2-adw-1

git clone https://github.com/micsxnn/the-harness.git
cd the-harness
python3 -m the_harness          # run from source
python3 -m unittest discover -s tests -v

./scripts/build-appimage.sh     # dist/The-Harness-<version>-x86_64.AppImage
```

## Architecture

```
the_harness/
  core/
    provider.py   OpenAI-compatible and native Anthropic SSE clients (stdlib only)
    agent.py      agent loop, approvals, cancellation
    tools.py      sandboxed file/shell/web tools, task plan (todo)
    context.py    three-tier compaction, self-calibrating token estimate
    sessions.py   JSON session store
    workspace.py  path sandbox
  ui/
    window.py     window, sessions, models, run events
    chat.py       transcript, streaming, tool cards
    markdown.py   small Markdown renderer
    theme.py      light/dark palettes and GTK CSS
    settings.py   appearance, agent policy, providers
```

The UI never touches the network or the filesystem directly: the agent runs in a worker thread, tools are executed by the core, and approvals are resolved through a small gate.

## Security model

- File tools are confined to the selected workspace; `..` and symlinks that escape it are rejected.
- `write`, `edit`, `bash`, and `webfetch` go through the access level. "Always allow" remembers the program of a simple command (`bash:git`), never a chain; a compound command runs without asking only when every segment is already trusted.
- Destructive commands (`rm -rf` of the root or home, `mkfs`, disk writes, fork bombs, `shutdown`) are refused in every mode, before any approval.
- The agent cannot rewrite its own `config.json`.
- API keys live in `~/.config/the-harness/config.json` (mode `0600`). They are never written to session files or logs.
- Sessions live in `~/.local/share/the-harness/sessions/`.
- No telemetry, no remote update check, no network access except the provider and explicit `webfetch` calls.

## Contributing

Contributions are welcome. Open an issue to discuss a change first, then send a pull request from a feature branch. Please keep changes focused, add tests when you change behavior, and run the test suite before submitting.

## License

MIT. Bundled third-party assets are listed in [NOTICE.md](NOTICE.md).
