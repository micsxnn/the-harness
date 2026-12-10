# Frontend do PR #1 e release 0.2.0 — plano

> **For agentic workers:** usar `superpowers:executing-plans` (execução nativa).
> Passos com checkbox (`- [ ]`) para acompanhamento.

**Goal:** Expor na UI as capacidades novas do PR #1, corrigir os dois bugs
bloqueantes da review e publicar a release 0.2.0 com um único AppImage.

**Architecture:** Eventos do `Agent` já carregam tudo que a UI precisa; o
trabalho é consumi-los no `HarnessWindow`, adicionar dois widgets novos
(`PlanPanel`, `ContextNotice`) e dois campos nas configurações. As correções de
backend ficam no núcleo, com testes.

**Tech Stack:** Python 3.12, GTK4, libadwaita, unittest, PyInstaller, appimagetool.

**Spec:** `docs/superpowers/specs/2026-12-10-pr1-frontend-release-design.md`

## Global Constraints

- Sem dependências novas.
- Textos de UI em português.
- Histórico salvo nunca é mutado pela compactação.
- 99 testes atuais devem continuar passando; `python3 -W default -m unittest discover -s tests`.
- Release 0.2.0 com apenas `The-Harness-0.2.0-x86_64.AppImage`.

## Review Focus

- Sessão Anthropic com várias tool calls no mesmo turno: papéis precisam
  alternar (`user` único com vários `tool_result`).
- Wire dentro do orçamento: não pode resumir nem gastar chamada extra.
- `todo` vazio ou malformado: painel some, nada quebra.
- `usage` sem `prompt_tokens`: medidor fica oculto, sem exceção.
- `rm -rf *` em `/`: bloqueado antes de qualquer aprovação.

---

### Task 1: Sumarizar só quando o wire não couber

**Files:**
- Modify: `the_harness/core/agent.py:166-195`
- Modify: `the_harness/core/context.py:172`
- Test: `tests/test_agent.py`, `tests/test_context.py`

**Interfaces:**
- Produces: `Agent._request` mantém a assinatura; `compact_wire` passa
  `chars_per_token` ao medir o corte.

- [ ] **Step 1: Escrever teste que falha** — histórico de ~6k chars com
  `context_budget` padrão e provider que conta chamadas: `run` deve fazer 1
  chamada de modelo e nenhum evento `context_summarized`.
- [ ] **Step 2: Rodar e ver falhar** — `python3 -m unittest tests.test_agent -v`.
- [ ] **Step 3: Implementar** — resumir apenas quando
  `estimate_tokens(history, estimator.chars_per_token) > budget`; no
  `compact_wire`, `estimate_tokens(wire, chars_per_token) <= budget_tokens`.
- [ ] **Step 4: Rodar testes** — toda a suíte passa.
- [ ] **Step 5: Commit** — `fix(contexto): só sumariza quando o wire excede o orçamento`.

### Task 2: Alternar papéis no payload Anthropic

**Files:**
- Modify: `the_harness/core/provider.py:458-518`
- Test: `tests/test_provider.py`

**Interfaces:**
- Produces: `AnthropicProvider._payload(...)` devolve `messages` com papéis
  alternados; tool results consecutivos viram um único `user` com vários blocos.

- [ ] **Step 1: Teste que falha** — histórico com 2 `tool` seguidos + mensagem
  `user` final; assertar que `payload["messages"]` tem no máximo um `user`
  consecutivo e que os dois `tool_result` estão no mesmo bloco.
- [ ] **Step 2: Rodar e ver falhar**.
- [ ] **Step 3: Implementar** — acumular blocos e fazer merge de mensagens
  adjacentes de mesmo papel antes de devolver o payload.
- [ ] **Step 4: Rodar testes**.
- [ ] **Step 5: Commit** — `fix(anthropic): funde mensagens de mesmo papel`.

### Task 3: Endurecer o bloqueio `rm -rf *`

**Files:**
- Modify: `the_harness/core/tools.py:47-54,143-161`
- Test: `tests/test_tools.py`

- [ ] **Step 1: Teste que falha** — `blocked_reason("bash", {"command": "cd / && rm -rf *"})` não é `None`; `rm -rf *` em pasta comum continua permitido.
- [ ] **Step 2: Rodar e ver falhar**.
- [ ] **Step 3: Implementar** — reconhecer `*`/`./*` como alvo de raiz quando o
  comando também muda para `/` (`cd /`, `cd ~`).
- [ ] **Step 4: Rodar testes**.
- [ ] **Step 5: Commit** — `seguranca: bloqueia rm -rf * na raiz`.

### Task 4: PlanPanel

**Files:**
- Create: `the_harness/ui/plan.py`
- Modify: `the_harness/ui/window.py`, `the_harness/ui/composer.py`,
  `the_harness/ui/theme.py`
- Test: `tests/test_plan.py`

**Interfaces:**
- Produces: `PlanPanel(Gtk.Box)` com `set_plan(items: list[dict[str, str]])`,
  `clear()`, `plan_from_arguments(arguments) -> list[dict[str,str]] | None`.
- `plan_from_arguments` é função pura, testável sem GTK.

- [ ] **Step 1: Teste que falha** — JSON `{"items":[{"content":"x","status":"in_progress"}]}` → lista limpa; JSON inválido → `None`; status desconhecido → `pending`.
- [ ] **Step 2: Rodar e ver falhar**.
- [ ] **Step 3: Implementar** — widget com cabeçalho "Plano · n/m", linhas com
  ícones `circle`/`loader-circle`/`check` e barra de progresso fina.
- [ ] **Step 4: Ligar** — `window` atualiza no `tool_start`/`tool_end` de `todo`;
  `chat.render_session` restaura o último plano; `begin_run` limpa.
- [ ] **Step 5: Rodar testes + app**.
- [ ] **Step 6: Commit** — `ui: painel de plano da tarefa (todo)`.

### Task 5: Avisos de contexto e medidor de tokens

**Files:**
- Modify: `the_harness/ui/chat.py`, `the_harness/ui/widgets.py`,
  `the_harness/ui/window.py`, `the_harness/ui/composer.py`,
  `the_harness/ui/theme.py`
- Test: `tests/test_context_events.py`

**Interfaces:**
- Produces: `ContextNotice(text: str, detail: str = "")` em widgets; `ChatView.context_notice(text, detail)`; `Composer.set_usage(used: int, budget: int)`.

- [ ] **Step 1: Teste que falha** — função pura `format_usage(used, budget)` → `"12,4k / 60k · 21%"`; acima de 80% sinaliza `warn`.
- [ ] **Step 2: Rodar e ver falhar**.
- [ ] **Step 3: Implementar** — `ContextNotice` recolhível; ligar os três eventos
  em `window._handle_event`; `usage` atualiza o composer.
- [ ] **Step 4: Rodar testes + app**.
- [ ] **Step 5: Commit** — `ui: avisos de compactação e medidor de contexto`.

### Task 6: Configurações de provedor

**Files:**
- Modify: `the_harness/ui/settings.py`, `the_harness/ui/theme.py`
- Test: `tests/test_config.py`

- [ ] **Step 1: Teste que falha** — salvar provedor com `kind="anthropic"` e
  `context_budget=120000` persiste e `make_provider` escolhe o cliente certo.
- [ ] **Step 2: Rodar e ver falhar**.
- [ ] **Step 3: Implementar** — dropdown "Tipo de API" e spin "Orçamento de
  contexto (mil tokens; 0 = padrão)" em `_build_provider`, incluídos em
  `_collect_provider`/`_load_provider`; busca de modelos usa o kind selecionado.
- [ ] **Step 4: Rodar testes**.
- [ ] **Step 5: Commit** — `ui: tipo de API e orçamento de contexto`.

### Task 7: Versão, merge e release

- [ ] **Step 1:** `APP_VERSION = "0.2.0"`; suíte completa.
- [ ] **Step 2:** resolver conflito de README com a main, commit.
- [ ] **Step 3:** push do branch e merge do PR #1 pela API do GitHub.
- [ ] **Step 4:** review comment no PR #1 com os achados.
- [ ] **Step 5:** build do AppImage (`scripts/build-appimage.sh`) com typelibs
  extraídos localmente.
- [ ] **Step 6:** smoke test visual via Broadway + screenshot.
- [ ] **Step 7:** tag `v0.2.0` e release com apenas o AppImage.
- [ ] **Step 8:** copiar o AppImage para `~/Área de trabalho`.
