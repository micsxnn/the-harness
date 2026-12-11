"""Headless mode: run the same agent loop in a terminal."""

from __future__ import annotations

import argparse
import sys
import threading

from .config import Config
from .core.agent import Agent, ApprovalGate
from .core.context import context_budget_for
from .core.provider import make_provider
from .core.sessions import SessionStore, make_title
from .core.tools import Tools
from .core.workspace import Workspace
from .version import APP_VERSION


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="the-harness",
        description="The Harness — runtime de agentes. Use --headless para rodar no terminal.",
    )
    parser.add_argument("prompt", nargs="*", help="o que o agente deve fazer")
    parser.add_argument("--headless", action="store_true", help="roda sem interface gráfica")
    parser.add_argument("--workspace", help="pasta de trabalho (padrão: a das configurações)")
    parser.add_argument("--provider", help="id do provedor configurado")
    parser.add_argument("--model", help="modelo a usar")
    parser.add_argument(
        "--plan",
        "--readonly",
        dest="plan",
        action="store_true",
        help="modo plano: bloqueia escrita, bash e webfetch (--readonly é o nome antigo)",
    )
    parser.add_argument("--save", action="store_true", help="salva a sessão e a deixa aberta na GUI")
    parser.add_argument("--version", action="version", version=f"The Harness {APP_VERSION}")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    prompt = " ".join(args.prompt).strip()
    if not prompt:
        if not sys.stdin.isatty():
            prompt = sys.stdin.read().strip()
        if not prompt:
            print("Diga o que fazer: the-harness --headless \"explique este projeto\"", file=sys.stderr)
            return 2

    config = Config.load()
    provider = config.provider(args.provider) if args.provider else config.active_provider
    if provider is None:
        print("Nenhum provedor configurado. Abra a interface e configure um.", file=sys.stderr)
        return 1
    model = args.model or config.active_model
    if not model:
        print("Nenhum modelo configurado.", file=sys.stderr)
        return 1
    key = config.api_key_for(provider)
    base = str(provider.get("base_url") or "")
    if not base:
        print("O provedor não tem base URL.", file=sys.stderr)
        return 1
    if not key and "localhost" not in base and "127.0.0.1" not in base:
        print("O provedor não tem API key.", file=sys.stderr)
        return 1

    workspace = Workspace(args.workspace or config.workspace, confined=config.approval != "full")
    messages: list[dict] = [{"role": "user", "content": prompt}]
    store = SessionStore()

    def emit(event: dict) -> None:
        kind = event.get("type")
        if kind == "assistant_delta":
            sys.stdout.write(str(event.get("text") or ""))
            sys.stdout.flush()
        elif kind == "tool_start":
            call = event.get("call") or {}
            print(f"\n→ {call.get('name')} {call.get('arguments')}", file=sys.stderr)
        elif kind == "tool_end":
            status = "ok" if event.get("ok") else "falhou"
            print(f"← {event.get('name')} ({status})", file=sys.stderr)
        elif kind == "error":
            print(f"\nerro: {event.get('message')}", file=sys.stderr)
        elif kind == "run_done":
            sys.stdout.write("\n")
            sys.stdout.flush()

    agent = Agent(
        make_provider(provider, model, key),
        Tools(workspace),
        emit=emit,
        cancel=threading.Event(),
        approval_mode="auto",
        gate=ApprovalGate(),
        max_steps=config.max_steps,
        context_budget=context_budget_for(provider),
        plan_mode=args.plan,
    )
    agent.run(messages)
    if args.save:
        session = store.create(
            workspace=str(workspace.root),
            provider_id=str(provider.get("id") or ""),
            provider_name=str(provider.get("name") or ""),
            model=model,
            title=make_title(prompt),
        )
        session["messages"] = messages
        store.save(session)
        config.data["last_session"] = session["id"]
        config.save()
        print(f"sessão salva: {session['id']}", file=sys.stderr)
    return 0
