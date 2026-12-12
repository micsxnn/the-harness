"""The agent's tool belt. Plain Python, no GUI dependencies, easy to test."""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shlex
import signal
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable

from .errors import Cancelled
from .browser import BrowserError, BrowserSession
from .preview import PreviewError, SelectionState, resolve_target
from .theme import ThemeError, ThemeStore
from .theme_photo import PhotoError, build_themes, extract_palette, read_image
from .workspace import Workspace, WorkspaceError

MAX_OUTPUT = 30_000
READ_LIMIT = 2_000
MAX_FILE_BYTES = 2_000_000

SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "dist",
    "build",
    ".cache",
    ".mypy_cache",
    ".pytest_cache",
    ".next",
    "target",
}

DANGEROUS_TOOLS = {"write", "edit", "bash", "webfetch", "browser"}

# Commands refused even in "full" mode: they wipe the disk, the home or the machine.
_ROOT_TARGETS = {"/", "/*", "~", "~/", "~/*", "$HOME", "$HOME/*", "${HOME}", "${HOME}/*"}
_RM_RE = re.compile(r"\brm\s+([^;&|()`\n]*)")
# `rm -rf *` is harmless in a project folder but wipes everything after `cd /` or `cd ~`.
_ROOT_STAR = {"*", "./*", ".*"}
_ROOT_CD_RE = re.compile(
    r"(?:^|[;&|]\s*)cd\s+(?:/|~|\$HOME|\$\{HOME\})(?=\s|$|[;&|])"
)
_DISK_RE = re.compile(r"\bof=/dev/(?:sd|hd|vd|xvd|nvme|mmcblk|disk)|>\s*/dev/(?:sd|hd|vd|xvd|nvme|mmcblk|disk)")
_COMMAND_START = r"(?:^|[;&|(`\n]|\$\()\s*(?:sudo\s+)?"
_MKFS_RE = re.compile(_COMMAND_START + r"mkfs(?:\.\w+)?\b")
_POWER_RE = re.compile(_COMMAND_START + r"(?:shutdown|reboot|poweroff|halt)\b")
FORK_BOMB = ":(){:|:&};:"

# Programs that run other programs: remembering one would approve whatever it runs.
WRAPPER_PROGRAMS = {
    "sh", "bash", "zsh", "dash", "ksh", "fish", "eval", "exec", "env", "sudo", "su", "doas",
    "xargs", "nohup", "time", "timeout", "nice", "watch", "ssh", "python", "python3", "node",
    "perl", "ruby", "php",
}
_COMPOUND_RE = re.compile(r"[;&|`<>\n(){}]")
_ASSIGNMENT_RE = re.compile(r"^[A-Za-z_]\w*=")


class ToolError(Exception):
    pass


def _default_theme_store() -> ThemeStore:
    from ..paths import themes_dir  # imported lazily, like the protected config path

    return ThemeStore(themes_dir())


def _photo_cache_dir() -> Path:
    """Where remote photos are kept so the app can serve them offline."""
    from ..paths import data_dir

    path = data_dir() / "theme-photos"
    path.mkdir(parents=True, exist_ok=True)
    return path


_PHOTO_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif"}
_PHOTO_LIMIT = 8_000_000
_PHOTO_NAME_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def _default_protected_paths() -> set[Path]:
    from ..paths import config_dir  # imported lazily: core stays independent of app packaging

    return {config_dir() / "config.json"}


def _leading(line: str) -> str:
    return line[: len(line) - len(line.lstrip())]


def _reindented(new_lines: list[str], file_lead: str, model_lead: str) -> list[str]:
    """Rewrite new lines with the file's indentation, keeping the model's relative one.

    In fuzzy mode the model's idea of the file's indentation was wrong, so the first
    matched line adopts the file's leading whitespace; every other line keeps whatever
    extra indentation it had on top of the old_string's first line. Blank lines stay
    blank, and tabs are left untouched.
    """
    if "\t" in file_lead or "\t" in model_lead:
        return list(new_lines)
    result = []
    for line in new_lines:
        if not line.strip():
            result.append("")
            continue
        lead = _leading(line)
        if lead.strip(" "):
            result.append(line)  # not plain spaces; keep as written
            continue
        relative = max(0, len(lead) - len(model_lead))
        result.append(file_lead + " " * relative + line[len(lead) :])
    return result


def _fuzzy_replace(text: str, old_string: str, new_string: str, replace_all: bool) -> str | None:
    """Replace old_string matching lines without leading/trailing whitespace, or None.

    A model often copies code with slightly wrong indentation or stray trailing
    spaces; per-line trimming still finds the right spot. Requires exactly one match
    unless replace_all is set.
    """
    file_lines = text.split("\n")
    old_lines = old_string.split("\n")
    stripped_old = [line.strip() for line in old_lines]
    norm = [line.strip() for line in file_lines]
    window = len(stripped_old)
    matches = [
        start
        for start in range(len(norm) - window + 1)
        if norm[start : start + window] == stripped_old
    ]
    if not matches or (len(matches) > 1 and not replace_all):
        return None
    new_lines = new_string.split("\n")
    model_lead = _leading(old_lines[0])
    for start in reversed(matches):
        file_lines[start : start + window] = _reindented(
            new_lines, _leading(file_lines[start]), model_lead
        )
    return "\n".join(file_lines)


def _arguments(arguments: str | dict[str, Any] | None) -> dict[str, Any]:
    """Tool arguments as a dict; anything malformed counts as empty."""
    if isinstance(arguments, dict):
        return arguments
    try:
        value = json.loads(arguments or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def blocked_reason(name: str, arguments: str | dict[str, Any] | None) -> str | None:
    """Why a command must never run, or None. Only `bash` is checked."""
    if name != "bash":
        return None
    command = str(_arguments(arguments).get("command") or "")
    for match in _RM_RE.finditer(command):
        tokens = [token.strip("'\"") for token in match.group(1).split()]
        recursive = any(re.match(r"-[a-zA-Z]*[rR]", token) or token == "--recursive" for token in tokens)
        root_target = any(token in _ROOT_TARGETS for token in tokens)
        root_star = any(token in _ROOT_STAR for token in tokens) and bool(
            _ROOT_CD_RE.search(command[: match.start()])
        )
        if recursive and (root_target or root_star):
            return "remoção recursiva da raiz ou da pasta pessoal"
    if _MKFS_RE.search(command):
        return "formatação de disco (mkfs)"
    if _DISK_RE.search(command):
        return "escrita direta em dispositivo de disco"
    if FORK_BOMB in re.sub(r"\s+", "", command):
        return "fork bomb"
    if _POWER_RE.search(command):
        return "desligar ou reiniciar o computador"
    return None


def split_command(command: str) -> list[str]:
    """Split a command line into its top-level segments, respecting quotes.

    Chained commands are approved only when every segment is allowed, so the split
    must survive quoting: `echo 'a && b'` is one segment. Anything the scanner cannot
    see through safely (subshells, command substitution, here-doc openers) makes the
    whole line one atomic segment the caller should treat as un-rememberable.
    """
    segments: list[str] = []
    buffer: list[str] = []
    quote: str | None = None
    index = 0
    while index < len(command):
        char = command[index]
        if quote:
            buffer.append(char)
            if char == quote:
                quote = None
        elif char in "'\"":
            quote = char
            buffer.append(char)
        elif command.startswith("&&", index) or command.startswith("||", index):
            segments.append("".join(buffer))
            buffer = []
            index += 2
            continue
        elif char in ";|\n":
            segments.append("".join(buffer))
            buffer = []
        elif char in "(<`>":
            return None  # subshell, command substitution or redirection: opaque to approval
        else:
            buffer.append(char)
        index += 1
    segments.append("".join(buffer))
    segments = [segment.strip() for segment in segments if segment.strip()]
    return segments


def _simple_key(command: str) -> str | None:
    simple = re.sub(r"\d*>&\d+", "", command)  # "2>&1" is not a redirect to a file
    if "$(" in simple or "${" in simple or "`" in simple:
        return None
    try:
        tokens = shlex.split(simple)
    except ValueError:
        return None
    if not tokens or _ASSIGNMENT_RE.match(tokens[0]):
        return None
    program = os.path.basename(tokens[0])
    if program in WRAPPER_PROGRAMS:
        return None
    return f"bash:{program}"


def permission_keys(name: str, arguments: str | dict[str, Any] | None) -> list[str] | None:
    """Keys an approval would honor: the tool, or one `bash:<program>` per segment.

    None means "this call can never be auto-allowed": a wrapper program, an
    assignment, command substitution or nothing scannable at the start.
    """
    if name != "bash":
        return [name]
    command = str(_arguments(arguments).get("command") or "")
    command = re.sub(r"\d*>&\d+", "", command)  # "2>&1" is a stream redirect, not a file
    segments = split_command(command)
    if not segments:
        return None
    keys = [_simple_key(segment) for segment in segments]
    if any(key is None for key in keys):
        return None
    return keys


def permission_key(name: str, arguments: str | dict[str, Any] | None) -> str | None:
    """Single key for a simple invocation; None when there is anything to distrust."""
    keys = permission_keys(name, arguments)
    if keys is None or len(keys) != 1:
        return None
    return keys[0]


def _truncate(text: str, limit: int = MAX_OUTPUT) -> str:
    if len(text) <= limit:
        return text
    head = text[: limit - 800]
    tail = text[-400:]
    return (
        f"{head}\n\n… saída truncada ({len(text):,} caracteres; limite {limit:,}) …\n\n{tail}"
    )


def _is_binary(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            chunk = handle.read(4096)
    except OSError:
        return False
    return b"\x00" in chunk


def _kill_tree(process: subprocess.Popen) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def _drain(process: subprocess.Popen) -> tuple[str, str]:
    """Collect what the killed process wrote; give up if a stray child still holds the pipes."""
    try:
        stdout, stderr = process.communicate(timeout=2)
    except subprocess.TimeoutExpired:
        return "", ""
    return stdout or "", stderr or ""


class _HTMLText(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "section", "article"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "svg", "noscript"}:
            self.skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "svg", "noscript"} and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skip:
            self.parts.append(data)

    def text(self) -> str:
        value = "".join(self.parts)
        value = re.sub(r"[ \t\f\v]+", " ", value)
        value = re.sub(r"\n\s*\n+", "\n\n", value)
        return value.strip()


_TODO_STATES = ("pending", "in_progress", "completed")


class Tools:
    def __init__(
        self,
        workspace: Workspace,
        protected_paths: set[Path] | None = None,
        theme_store: ThemeStore | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
        selection: SelectionState | None = None,
    ):
        self.workspace = workspace
        # Task plan for the current run; the `todo` tool rewrites it whole.
        self.todos: list[dict[str, str]] = []
        # The agent must not rewrite its own permission settings: a model that could
        # edit the harness config could grant itself approvals on the next launch.
        self.protected_paths = protected_paths if protected_paths is not None else _default_protected_paths()
        self.theme_store = theme_store
        self.on_event = on_event
        self.selection = selection if selection is not None else SelectionState()
        self.browser = BrowserSession()

    def _event(self, payload: dict[str, Any]) -> None:
        if self.on_event is not None:
            self.on_event(payload)

    # --------------------------------------------------------------- schemas
    def schemas(self) -> list[dict[str, Any]]:
        def fn(name: str, description: str, props: dict[str, Any], required: list[str]):
            return {
                "type": "function",
                "function": {
                    "name": name,
                    "description": description,
                    "parameters": {
                        "type": "object",
                        "properties": props,
                        "required": required,
                        "additionalProperties": False,
                    },
                },
            }

        return [
            fn(
                "read",
                "Read a UTF-8 text file inside the workspace. Returns numbered lines.",
                {
                    "path": {"type": "string", "description": "File path, relative to the workspace."},
                    "offset": {"type": "integer", "description": "First line (1-based). Default 1."},
                    "limit": {"type": "integer", "description": "How many lines. Default 2000."},
                },
                ["path"],
            ),
            fn(
                "write",
                "Create or overwrite a text file inside the workspace. Creates parent folders.",
                {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                ["path", "content"],
            ),
            fn(
                "edit",
                "Replace an exact string in a text file. Fails if old_string is missing or ambiguous.",
                {
                    "path": {"type": "string"},
                    "old_string": {"type": "string"},
                    "new_string": {"type": "string"},
                    "replace_all": {"type": "boolean", "description": "Replace every occurrence."},
                },
                ["path", "old_string", "new_string"],
            ),
            fn(
                "list",
                "List a folder inside the workspace (dirs first).",
                {"path": {"type": "string", "description": "Folder path. Default: workspace root."}},
                [],
            ),
            fn(
                "glob",
                "Find files by glob pattern, e.g. '**/*.py'. Paths are relative to the workspace.",
                {
                    "pattern": {"type": "string"},
                    "path": {"type": "string", "description": "Base folder. Default: workspace root."},
                },
                ["pattern"],
            ),
            fn(
                "grep",
                "Search file contents with a regular expression. Returns path:line: text.",
                {
                    "pattern": {"type": "string"},
                    "path": {"type": "string"},
                    "glob": {"type": "string", "description": "Only files matching this glob, e.g. '*.py'."},
                },
                ["pattern"],
            ),
            fn(
                "bash",
                "Run a shell command in the workspace root. Use it to build, test and inspect. Output is captured.",
                {
                    "command": {"type": "string"},
                    "timeout": {"type": "integer", "description": "Seconds. Default 120, max 600."},
                },
                ["command"],
            ),
            fn(
                "webfetch",
                "Fetch a URL and return readable text. Use for documentation.",
                {"url": {"type": "string"}},
                ["url"],
            ),
            fn(
                "browser",
                "Browse the web from a text snapshot: open a page, read numbered links, click one, "
                "search, go back/forward and find text. The user can watch it in the preview panel.",
                {
                    "action": {
                        "type": "string",
                        "enum": ["open", "snapshot", "links", "click", "back", "forward", "find", "search"],
                    },
                    "url": {"type": "string", "description": "For action=open."},
                    "ref": {"type": "integer", "description": "For action=click: a link number from the snapshot."},
                    "query": {"type": "string", "description": "For action=find or action=search."},
                },
                ["action"],
            ),
            fn(
                "preview",
                "Show a file of the workspace or a local dev-server URL in the app's preview panel. "
                "Use action=select to let the user pick elements; their numbered selection reaches you as a message.",
                {
                    "action": {"type": "string", "enum": ["open", "select", "selection", "clear"]},
                    "target": {"type": "string", "description": "Path inside the workspace or an http(s) URL."},
                },
                ["action"],
            ),
            fn(
                "theme",
                "Customize the app's look. action=options presents theme cards for the user to choose; "
                "action=photo builds themes FROM A PHOTO: pass the image URL or an absolute path and the app "
                "extracts its colours, uses it as the wallpaper and offers the themes (Apple-style presets); "
                "action=apply applies a saved id or an inline theme; action=list shows saved themes. "
                "A theme has name, description, colors (window/content/sidebar/text/accent/user_bubble/...), "
                "background_image (absolute path or URL) and background_dim (0-0.85).",
                {
                    "action": {"type": "string", "enum": ["options", "apply", "list", "photo"]},
                    "photo": {
                        "type": "string",
                        "description": "For action=photo: https URL or absolute path of the picture.",
                    },
                    "count": {
                        "type": "integer",
                        "description": "For action=photo: how many themes to offer (1-6, default 4).",
                    },
                    "id": {"type": "string", "description": "Saved theme id for action=apply."},
                    "theme": {
                        "type": "object",
                        "description": "Theme for action=apply when no id is given.",
                        "properties": {
                            "name": {"type": "string"},
                            "description": {"type": "string"},
                            "colors": {"type": "object"},
                            "background_image": {"type": "string"},
                            "background_dim": {"type": "number"},
                        },
                        "additionalProperties": True,
                    },
                    "options": {
                        "type": "array",
                        "description": "4 themes for action=options.",
                        "items": {"type": "object", "additionalProperties": True},
                    },
                },
                ["action"],
            ),
            fn(
                "todo",
                "Keep the task plan. Send the WHOLE list every time: it replaces the previous one. "
                "Use it for any task with 3+ steps; the rendered plan survives context compaction.",
                {
                    "items": {
                        "type": "array",
                        "description": "Full plan. status: pending, in_progress (at most one) or completed.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "content": {"type": "string"},
                                "status": {
                                    "type": "string",
                                    "enum": ["pending", "in_progress", "completed"],
                                },
                            },
                            "required": ["content", "status"],
                            "additionalProperties": False,
                        },
                    },
                },
                ["items"],
            ),
        ]

    # ------------------------------------------------------------------ run
    def run(
        self,
        name: str,
        arguments: str | dict[str, Any] | None,
        cancel: threading.Event | None = None,
    ) -> str:
        args = self._parse_args(arguments)
        handler = getattr(self, f"_tool_{name}", None)
        if handler is None:
            raise ToolError(f"ferramenta desconhecida: {name}")
        reason = blocked_reason(name, args)
        if reason:
            raise ToolError(f"comando bloqueado pelo harness: {reason}")
        extra = {"cancel": cancel} if name == "bash" else {}
        try:
            return _truncate(handler(**args, **extra))
        except WorkspaceError as exc:
            raise ToolError(str(exc)) from exc
        except TypeError as exc:
            raise ToolError(f"argumentos inválidos para {name}: {exc}") from exc

    @staticmethod
    def _parse_args(arguments: str | dict[str, Any] | None) -> dict[str, Any]:
        if arguments is None or arguments == "":
            return {}
        if isinstance(arguments, dict):
            return arguments
        try:
            value = json.loads(arguments)
        except json.JSONDecodeError as exc:
            raise ToolError(f"JSON inválido nos argumentos: {exc}") from exc
        if not isinstance(value, dict):
            raise ToolError("os argumentos precisam ser um objeto JSON")
        return value

    # --------------------------------------------------------------- tools
    def _tool_browser(
        self,
        action: str,
        url: str | None = None,
        ref: int | None = None,
        query: str | None = None,
    ) -> str:
        """Text-first browsing; every navigation is mirrored in the UI panel."""
        try:
            if action == "open":
                if not url:
                    raise ToolError("action=open precisa de url")
                result = self.browser.open(url)
            elif action == "snapshot":
                result = self.browser.snapshot()
            elif action == "links":
                result = self.browser.links()
            elif action == "click":
                if ref is None:
                    raise ToolError("action=click precisa de ref")
                result = self.browser.click(ref)
            elif action == "back":
                result = self.browser.back()
            elif action == "forward":
                result = self.browser.forward()
            elif action == "find":
                result = self.browser.find(query or "")
            elif action == "search":
                result = self.browser.search(query or "")
            else:
                raise ToolError(f"ação de navegador desconhecida: {action}")
        except BrowserError as exc:
            raise ToolError(str(exc)) from exc
        if action in {"open", "click", "back", "forward", "search"} and self.browser.page:
            self._event(
                {
                    "type": "browser_open",
                    "url": self.browser.page.url,
                    "title": self.browser.page.title,
                }
            )
        return result

    def _tool_preview(self, action: str, target: str | None = None) -> str:
        """Open the preview panel on a file/URL, or query the user's element selection."""
        if action == "open":
            if not target:
                raise ToolError("action=open precisa de target")
            try:
                resolved = resolve_target(self.workspace.root, target)
            except PreviewError as exc:
                raise ToolError(str(exc)) from exc
            self._event({"type": "preview_open", "target": resolved})
            return f"preview aberto: {resolved['name']} ({resolved['url']})"
        if action == "select":
            self._event({"type": "preview_select"})
            return "modo de seleção ativado no preview; o usuário escolhe os elementos e envia."
        if action == "selection":
            return self.selection.text() or "(nada selecionado no preview)"
        if action == "clear":
            self.selection.update([])
            self._event({"type": "preview_clear"})
            return "seleção limpa"
        raise ToolError(f"ação de preview desconhecida: {action}")

    def _tool_theme(
        self,
        action: str,
        id: str | None = None,
        theme: dict[str, Any] | None = None,
        options: list[dict[str, Any]] | None = None,
        photo: str | None = None,
        count: int = 4,
    ) -> str:
        """Let the agent propose and apply the app's visual theme."""
        if self.theme_store is None:
            self.theme_store = _default_theme_store()
        try:
            if action == "options":
                if not options:
                    raise ToolError("action=options precisa de options")
                if len(options) > 6:
                    raise ToolError("no máximo 6 opções por vez")
                records = [self.theme_store.save(option) for option in options]
                self._event({"type": "theme_options", "themes": records})
                names = ", ".join(record["name"] for record in records)
                return f"{len(records)} opções de tema apresentadas: {names}. O usuário escolhe no app."
            if action == "apply":
                record = self.theme_store.load(id) if id else self.theme_store.save(theme or {})
                if record is None:
                    raise ToolError(f"tema não encontrado: {id}")
                self._event({"type": "theme_apply", "theme": record})
                return f"tema aplicado: {record['name']} ({record['id']})"
            if action == "photo":
                return self._theme_from_photo(photo, count)
            if action == "list":
                records = self.theme_store.list()
                if not records:
                    return "(nenhum tema personalizado salvo)"
                return chr(10).join(f"{record['id']} — {record['name']}" for record in records)
        except ThemeError as exc:
            raise ToolError(str(exc)) from exc
        raise ToolError(f"ação de tema desconhecida: {action}")

    def _theme_photo_file(self, photo: str) -> tuple[Path, str]:
        """Resolve the picture: a local absolute path or a downloaded URL."""
        value = str(photo or "").strip()
        if not value:
            raise ToolError("action=photo precisa de photo (URL ou caminho absoluto)")
        if value.startswith(("http://", "https://")):
            suffix = Path(urllib.parse.urlparse(value).path).suffix.lower()
            if suffix not in _PHOTO_SUFFIXES:
                suffix = ".jpg"
            name = _PHOTO_NAME_RE.sub("-", value)[-60:] or "foto"
            target = _photo_cache_dir() / f"{name.rsplit('.', 1)[0][:48]}{suffix}"
            request = urllib.request.Request(
                value,
                headers={"User-Agent": "TheHarness/0.2 (+https://github.com/micsxnn/the-harness)"},
            )
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    raw = response.read(_PHOTO_LIMIT + 1)
            except urllib.error.HTTPError as exc:
                raise ToolError(f"HTTP {exc.code} ao baixar a foto") from exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                raise ToolError(f"falha ao baixar a foto: {exc}") from exc
            if len(raw) > _PHOTO_LIMIT:
                raise ToolError("a foto é grande demais (máximo 8 MB)")
            try:
                target.write_bytes(raw)
            except OSError as exc:
                raise ToolError(f"não foi possível guardar a foto: {exc}") from exc
            return target, "url"
        target = Path(value).expanduser()
        if not target.is_absolute():
            target = self.workspace.root / target
        if not target.is_file():
            raise ToolError(f"foto não encontrada: {value}")
        return target, "file"

    def _theme_from_photo(self, photo: str | None, count: int) -> str:
        target, origin = self._theme_photo_file(photo or "")
        if target.suffix.lower() != ".png":
            raise ToolError(
                "para tirar as cores a foto precisa ser PNG; para outros formatos use theme action=apply "
                "com background_image e escolha as cores de referência"
            )
        try:
            palette = extract_palette(read_image(target))
        except PhotoError as exc:
            raise ToolError(str(exc)) from exc
        themes = build_themes(palette, photo=str(target))
        records = [
            self.theme_store.save({**item, "palette": palette.as_dict(), "photo_origin": origin})
            for item in themes
        ]
        self._event({"type": "theme_options", "themes": records})
        names = ", ".join(record["name"] for record in records)
        return (
            f"{len(records)} temas gerados a partir de {target.name}: {names}. "
            "O usuário escolhe no app; a foto vira o papel de parede."
        )

    def _tool_todo(self, items: list[dict[str, Any]]) -> str:
        """Replace the whole task plan and render it.

        The list lives on the Tools instance, which exists for one run, so a new
        run starts fresh. The rendered plan comes back as a tool result every
        call, which keeps the plan in the newest history entries and lets it
        survive context pruning of older outputs.
        """
        if not isinstance(items, list):
            raise ToolError("items deve ser uma lista")
        clean: list[dict[str, str]] = []
        for entry in items:
            content = str((entry or {}).get("content") or "").strip()
            status = str((entry or {}).get("status") or "pending")
            if not content:
                raise ToolError("cada item precisa de content")
            if status not in _TODO_STATES:
                raise ToolError(f"status inválido: {status} (use {', '.join(_TODO_STATES)})")
            clean.append({"content": content, "status": status})
        active = [item for item in clean if item["status"] == "in_progress"]
        if len(active) > 1:
            raise ToolError(f"só um item pode estar in_progress ({len(active)} recebidos)")
        self.todos = clean
        if not clean:
            return "(plano vazio)"
        marks = {"pending": "pendente", "in_progress": "em andamento", "completed": "concluído"}
        lines = ["# Plano da tarefa"]
        for position, item in enumerate(clean, 1):
            lines.append(f"{position}. [{marks[item['status']]}] {item['content']}")
        left = sum(1 for item in clean if item["status"] != "completed")
        lines.append(f"({left} item(ns) restante(s))")
        return "\n".join(lines)

    def _tool_read(self, path: str, offset: int = 1, limit: int = READ_LIMIT) -> str:
        target = self.workspace.resolve(path)
        if not target.exists() or not target.is_file():
            raise ToolError(f"arquivo não encontrado: {path}")
        if _is_binary(target):
            raise ToolError(f"arquivo binário: {path}")
        try:
            text = target.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise ToolError(f"não foi possível ler {path}: {exc}") from exc
        lines = text.splitlines()
        start = max(1, int(offset)) - 1
        count = max(1, min(int(limit), READ_LIMIT * 4))
        chunk = lines[start : start + count]
        body = "\n".join(f"{start + i + 1:6d}\t{line}" for i, line in enumerate(chunk))
        if not chunk:
            return f"(vazio) {path}"
        header = f"# {path} — linhas {start + 1}–{start + len(chunk)} de {len(lines)}\n"
        if start + len(chunk) < len(lines):
            body += f"\n… restam {len(lines) - start - len(chunk)} linhas …"
        return header + body

    def _guard_protected(self, target: Path) -> None:
        if target in self.protected_paths:
            raise ToolError("arquivo protegido do harness: o agente não pode alterá-lo")

    def _tool_write(self, path: str, content: str) -> str:
        target = self.workspace.resolve(path)
        self._guard_protected(target)
        if target == self.workspace.root:
            raise ToolError("não é possível sobrescrever a pasta do workspace")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"escrito {self.workspace.relative(target)} ({len(content.encode('utf-8')):,} bytes)"

    def _tool_edit(
        self,
        path: str,
        old_string: str,
        new_string: str,
        replace_all: bool = False,
    ) -> str:
        target = self.workspace.resolve(path)
        self._guard_protected(target)
        if not target.is_file():
            raise ToolError(f"arquivo não encontrado: {path}")
        if not old_string:
            raise ToolError("old_string não pode ser vazio")
        text = target.read_text(encoding="utf-8")
        occurrences = text.count(old_string)
        if occurrences == 1:
            updated = text.replace(old_string, new_string, 1)
        elif occurrences > 1 and replace_all:
            updated = text.replace(old_string, new_string)
        elif occurrences > 1:
            raise ToolError(
                f"old_string aparece {occurrences} vezes; use replace_all ou inclua mais contexto"
            )
        else:
            # Exact match failed; try again ignoring leading/trailing whitespace per line.
            fuzzy = _fuzzy_replace(text, old_string, new_string, replace_all)
            if fuzzy is None:
                raise ToolError("old_string não encontrado no arquivo")
            updated = fuzzy
        target.write_text(updated, encoding="utf-8")
        return f"editado {self.workspace.relative(target)} ({occurrences or 1} ocorrência(s))"

    def _tool_list(self, path: str = ".") -> str:
        target = self.workspace.resolve(path)
        if not target.is_dir():
            raise ToolError(f"não é uma pasta: {path}")
        entries = sorted(
            target.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower())
        )
        lines = []
        for entry in entries[:500]:
            rel = self.workspace.relative(entry)
            if entry.is_dir():
                lines.append(f"dir   {rel}/")
            else:
                try:
                    size = entry.stat().st_size
                except OSError:
                    size = 0
                lines.append(f"file  {rel}  ({size:,} bytes)")
        extra = "" if len(entries) <= 500 else f"\n… {len(entries) - 500} entradas omitidas"
        return (f"# {self.workspace.relative(target) or '.'}\n" + "\n".join(lines)) if lines else f"(vazio) {path}{extra}"

    def _tool_glob(self, pattern: str, path: str = ".") -> str:
        base = self.workspace.resolve(path)
        if not base.is_dir():
            raise ToolError(f"não é uma pasta: {path}")
        try:
            matches = sorted(
                base.glob(pattern), key=lambda item: (not item.is_dir(), str(item).lower())
            )
        except (ValueError, OSError) as exc:
            raise ToolError(f"padrão inválido: {exc}") from exc
        rows = []
        for match in matches[:300]:
            if any(part in SKIP_DIRS for part in match.relative_to(base).parts):
                continue
            suffix = "/" if match.is_dir() else ""
            rows.append(self.workspace.relative(match) + suffix)
        if not rows:
            return "(nenhum resultado)"
        extra = "" if len(matches) <= 300 else f"\n… {len(matches) - 300} resultados omitidos"
        return "\n".join(rows) + extra

    def _tool_grep(self, pattern: str, path: str = ".", glob: str | None = None) -> str:
        base = self.workspace.resolve(path)
        try:
            regex = re.compile(pattern)
        except re.error as exc:
            raise ToolError(f"regex inválida: {exc}") from exc
        results: list[str] = []
        scanned = 0
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
            for filename in files:
                if glob and not fnmatch.fnmatch(filename, glob):
                    continue
                file_path = Path(root) / filename
                try:
                    if file_path.stat().st_size > MAX_FILE_BYTES or _is_binary(file_path):
                        continue
                except OSError:
                    continue
                scanned += 1
                if scanned > 5000:
                    break
                try:
                    with file_path.open("r", encoding="utf-8", errors="replace") as handle:
                        for number, line in enumerate(handle, 1):
                            if regex.search(line):
                                rel = self.workspace.relative(file_path)
                                results.append(f"{rel}:{number}: {line.rstrip()[:400]}")
                                if len(results) >= 200:
                                    break
                except OSError:
                    continue
                if len(results) >= 200:
                    break
            if len(results) >= 200 or scanned > 5000:
                break
        if not results:
            return "(nenhum resultado)"
        note = "\n… limite de 200 resultados atingido" if len(results) >= 200 else ""
        return "\n".join(results) + note

    def _tool_bash(self, command: str, timeout: int = 120, cancel: threading.Event | None = None) -> str:
        seconds = max(1, min(int(timeout or 120), 600))
        env = dict(os.environ)
        env.update({"TERM": "dumb", "NO_COLOR": "1", "CLICOLOR": "0", "PAGER": "cat"})
        started = time.monotonic()
        # A new session lets us kill the whole tree (shell + children), not just the shell.
        process = subprocess.Popen(
            command,
            shell=True,
            cwd=str(self.workspace.root),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            env=env,
            start_new_session=True,
        )
        deadline = started + seconds
        while True:
            try:
                stdout, stderr = process.communicate(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                if cancel is not None and cancel.is_set():
                    _kill_tree(process)
                    _drain(process)
                    raise Cancelled()
                if time.monotonic() >= deadline:
                    _kill_tree(process)
                    stdout, stderr = _drain(process)
                    partial = (stdout or "") + (stderr or "")
                    return f"$ {command}\n(timeout de {seconds}s)\n{_truncate(partial, 10_000)}"
        elapsed = time.monotonic() - started
        output = stdout
        if stderr:
            output += ("\n" if output else "") + stderr
        output = output.rstrip() or "(sem saída)"
        return f"$ {command}\nexit {process.returncode} · {elapsed:.1f}s\n{_truncate(output)}"

    def _tool_webfetch(self, url: str) -> str:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            raise ToolError("apenas URLs http/https são permitidas")
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "TheHarness/0.1 (+https://github.com/micsxnn/the-harness)"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                content_type = response.headers.get("content-type", "")
                raw = response.read(2_500_000)
        except urllib.error.HTTPError as exc:
            raise ToolError(f"HTTP {exc.code} ao buscar {url}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ToolError(f"falha ao buscar {url}: {exc}") from exc
        charset = "utf-8"
        match = re.search(r"charset=([\w-]+)", content_type, re.I)
        if match:
            charset = match.group(1)
        text = raw.decode(charset, errors="replace")
        if "html" in content_type or text.lstrip().startswith("<"):
            parser = _HTMLText()
            parser.feed(text)
            text = parser.text()
        header = f"# {url}\n"
        return header + _truncate(text, 40_000)


def tool_summary(name: str, arguments: str | dict[str, Any] | None) -> str:
    """A short human summary for the UI."""
    try:
        args = Tools._parse_args(arguments)
    except ToolError:
        return str(arguments or "")[:160]
    if name == "bash":
        return str(args.get("command", ""))[:200]
    if name in {"read", "write", "edit", "list"}:
        return str(args.get("path", "."))
    if name == "glob":
        return str(args.get("pattern", ""))
    if name == "grep":
        pattern = str(args.get("pattern", ""))
        where = args.get("glob") or args.get("path") or "."
        return f"{pattern}  ·  {where}"
    if name == "webfetch":
        return str(args.get("url", ""))
    if name == "browser":
        return f"{args.get('action', 'open')} {args.get('url') or args.get('query') or ''}".strip()
    if name == "preview":
        return f"{args.get('action', 'open')} {args.get('target') or ''}".strip()
    if name == "theme":
        return f"{args.get('action', 'options')} {args.get('id') or ''}".strip()
    return ", ".join(f"{key}={value}" for key, value in args.items())[:160]


def tool_icon(name: str) -> str:
    return {
        "read": "th-file-text-symbolic",
        "write": "th-file-plus-symbolic",
        "edit": "th-file-pen-symbolic",
        "list": "th-folder-symbolic",
        "glob": "th-search-symbolic",
        "grep": "th-search-symbolic",
        "bash": "th-terminal-symbolic",
        "webfetch": "th-globe-symbolic",
        "browser": "th-globe-symbolic",
        "preview": "th-monitor-symbolic",
        "theme": "th-palette-symbolic",
    }.get(name, "th-command-symbolic")
