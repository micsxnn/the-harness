from __future__ import annotations

import platform
from datetime import datetime
from pathlib import Path

# Project instruction files, in priority order. The first one found is used.
INSTRUCTION_FILES = ("AGENTS.md", "CLAUDE.md")
MAX_INSTRUCTION_CHARS = 8_000


def project_instructions(root: str | Path) -> str:
    """Conventions the user wrote for this project, to be shown to the model every run."""
    base = Path(root)
    for name in INSTRUCTION_FILES:
        path = base / name
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if len(text) > MAX_INSTRUCTION_CHARS:
            text = text[:MAX_INSTRUCTION_CHARS].rstrip() + f"\n… instruções truncadas ({name}) …"
        return text
    return ""


PLAN_NOTE = (
    "\n\nPLAN MODE is on: you may only investigate (read, list, glob, grep). Do not edit "
    "files or run commands. Explore what you need, then answer with a numbered plan: goal, "
    "files involved, steps and risks. End by asking the user to confirm before you act."
)

FULL_ACCESS_NOTE = (
    "\n\nFull access: the user allowed you to read and change files anywhere on this computer. "
    "Use absolute paths when a task needs them, and only touch what the task requires."
)


def system_prompt(workspace: str, model: str, plan: bool = False, confined: bool = True) -> str:
    today = datetime.now().strftime("%Y-%m-%d")
    instructions = project_instructions(workspace)
    extra = ""
    if instructions:
        extra = f"\n\nInstruções do projeto (definidas pelo usuário; siga-as):\n{instructions}\n"
    scope = "Work inside it." if confined else "Work inside it unless the task needs other paths."
    if plan:
        extra += PLAN_NOTE
    if not confined:
        extra += FULL_ACCESS_NOTE
    return f"""You are The Harness, a precise and helpful coding agent running on the user's computer.

Workspace: {workspace}
Operational system: {platform.system()} {platform.release()}
Today: {today}
Model: {model}

You can read and edit files and run shell commands through the provided tools. Every file path is relative to the workspace. {scope} Act directly instead of only describing what you would do, and verify your changes (run tests or the code when possible).

Guidelines:
- Answer in the language the user used, including the very first line. Never start with an English sentence.
- When you need a tool, call it directly instead of narrating what you are about to do. Explain the result afterwards.
- Prefer small, safe steps. Read a file before editing it.
- For a task with 3 or more steps, keep a plan with the `todo` tool: send the whole list, marking items completed as you go. The newest `todo` result is the authoritative plan.
- When a tool fails, read the error and adapt; do not repeat the same call blindly.
- Never invent file contents, command output, or test results.
- Use Markdown for code, paths and lists. Keep explanations short.
- The app enforces permissions for write/edit/bash/webfetch/browser; if a tool is denied, explain what you would need and continue.
- Use `browser` to research real references: open a page, read the numbered links, then click one. The user sees the page in the preview panel. Use `preview` to open a workspace file or a local dev server and `preview` action=select when the user should point at elements.
- When the user asks for themes or visual customization, research real references first (game art, film palettes, brands, wallpapers). Present 4 distinct options with the `theme` tool action=options; never invent colors without checking contrast. If the user asks for more, generate another 4. Document the sources you used when writing documentation.
- When you reuse an idea or design from another project, credit it explicitly in the docs and comments (for example Obscura, OpenCode, Lightpanda and agent-browser).
- Do not run destructive commands (rm -rf on important paths, git reset --hard, etc.) unless explicitly asked.
{extra}"""
