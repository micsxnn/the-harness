# The Harness

A native, open-source **agent runtime for Linux** — a desktop app that gives an LLM real tools, a workspace, permissions and persistent sessions, with a calm macOS-inspired interface built on GTK4 and libadwaita.

![The Harness](docs/screenshot.png)

## What it does

The Harness runs an agent loop against any **OpenAI-compatible** API:

- streams responses token by token;
- calls tools (`read`, `write`, `edit`, `list`, `glob`, `grep`, `bash`, `webfetch`);
- shows every tool call in an expandable card with its full output;
- asks for permission before writing files, running commands or fetching URLs;
- keeps sessions on disk, with search, rename and delete;
- works headless too, with the same runtime.

It is deliberately small: Python + GTK4, no Electron, no bundled browser, no account. Your API key stays on your machine.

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

- Linux x86_64 with a Wayland or X11 session;
- GTK 4 and libadwaita are bundled inside the AppImage;
- a provider with an OpenAI-compatible `/chat/completions` endpoint and tool calling, or the native Anthropic Messages API.

## Configure a provider

Open **Ajustes** (`Ctrl+,`) → **Provedor**. Presets are included for Numes, OpenAI, OpenRouter, Anthropic (native API), Groq, Ollama and LM Studio; any compatible endpoint works.

| Field | Example |
| --- | --- |
| Base URL | `https://api.openai.com/v1` |
| API key | your key (stored with `0600` permissions) |
| Model | `gpt-4o-mini`, `deepseek/deepseek-v4.1-flash:free`, `llama3.1`… |

“Buscar modelos” lists the models exposed by the endpoint. Select one, then **Salvar provedor**. Local endpoints (Ollama/LM Studio) do not need a real key.

## Using it

- **Enter** sends, **Shift+Enter** inserts a newline.
- **Ctrl+N** new session, **Ctrl+,** settings, **Ctrl+B** sidebar, **Ctrl+L** focus the composer, **Esc** stops a run.
- The composer pill cycles the access level:
  - **Aprovar** — asks before `write`, `edit`, `bash` and `webfetch`;
  - **Automático** — runs everything without asking;
  - **Acesso total** — runs everything without asking and may touch paths outside the workspace.
- The **Plano** toggle in the composer blocks `write`, `edit`, `bash` and `webfetch`: the agent investigates and proposes a numbered plan, then waits for your go-ahead.
- The workspace button at the bottom of the sidebar chooses the folder the agent can touch. Outside **Acesso total**, paths are sandboxed to it.

## Headless mode

The same agent loop runs in a terminal — useful for scripts and CI:

```bash
./The-Harness-*.AppImage --headless "rode os testes e corrija a falha" \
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

The build script downloads PyInstaller and appimagetool on first run, bundles Python, GTK4, libadwaita, Inter, JetBrains Mono and the Lucide icons into a single AppImage, and writes `latest-linux.yml` for auto-update feeds.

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
- `write`, `edit`, `bash` and `webfetch` go through the approval mode. "Always allow" remembers the program of a simple command (`bash:git`), never a chain; a compound command runs without asking only when every segment is already trusted.
- Destructive commands (`rm -rf` of the root or home, `mkfs`, disk writes, fork bombs, `shutdown`) are refused in every mode, before any approval.
- The agent cannot rewrite its own `config.json`.
- API keys live in `~/.config/the-harness/config.json` (mode `0600`). They are never written to session files or logs.
- Sessions live in `~/.local/share/the-harness/sessions/`.
- No telemetry, no remote update check, no network access except the provider and explicit `webfetch` calls.

## License

MIT. Bundled third-party assets are listed in [NOTICE.md](NOTICE.md).
