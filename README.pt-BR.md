<p align="center">
  <img src="the_harness/resources/icon.png" alt="Logotipo do The Harness" width="128" height="128">
</p>

<h1 align="center">The Harness</h1>

<p align="center">
  <strong>Um runtime de agentes nativo e open-source para Linux.</strong><br>
  Dê a um LLM ferramentas reais, um workspace, permissões e sessões persistentes — em um app desktop calmo e rápido.
</p>

<p align="center">
  <a href="README.md">Read in English 🇺🇸</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/plataforma-Linux-blue" alt="Plataforma: Linux">
  <img src="https://img.shields.io/badge/UI-web%20%7C%20GTK4%20%2B%20libadwaita-green" alt="UI: web ou GTK4 + libadwaita">
  <img src="https://img.shields.io/badge/linguagem-Python-yellow" alt="Linguagem: Python">
  <img src="https://img.shields.io/badge/licen%C3%A7a-MIT-lightgrey" alt="Licença: MIT">
</p>

---

## O que é o The Harness?

O The Harness é um aplicativo desktop que executa um loop de agente de IA contra qualquer API **compatível com OpenAI**: respostas em streaming, chamadas de ferramentas visíveis, aprovações explícitas e sessões que persistem no disco.

Ele é propositalmente pequeno e local-first:

- **Somente a biblioteca padrão do Python** — o runtime, o servidor HTTP local e a interface rodam num processo só. A interface é web e abre no seu navegador; a versão GTK4 continua disponível com `--native`.
- **Sua chave de API fica na sua máquina** — armazenada com permissões `0600`.
- **Sem telemetria, sem verificação remota de atualização** — o único acesso à rede é o seu provedor e as URLs que você pede explicitamente para buscar.

![The Harness](docs/screenshot.png)

## Recursos

- **Interface web estável** — colunas fixas, painéis que nunca cobrem o texto que você está lendo e um layout que se mantém do celular ao monitor ultrawide.
- **Respostas em streaming** — os tokens chegam conforme são gerados.
- **Ferramentas reais** — `read`, `write`, `edit`, `list`, `glob`, `grep`, `bash`, `webfetch`, `browser`, `preview`, `theme` e `todo`.
- **Chamadas de ferramentas transparentes** — cada chamada aparece em um cartão expansível, com a saída completa.
- **Níveis de acesso** — um menu no composer: pergunta antes de escrever arquivos ou rodar comandos, executa tudo automaticamente dentro do workspace, ou libera acesso total fora dele (com uma confirmação antes).
- **Medidor de contexto** — a porcentagem da janela do modelo em uso, com um cartão ao passar o mouse mostrando tokens, orçamento, passos e respostas.
- **Modo plano** — um botão que mantém o agente só investigando e apresentando um plano numerado.
- **Plano da tarefa** — a ferramenta `todo` alimenta um checklist fixo acima do composer.
- **Contexto que dura** — leituras antigas e saídas de ferramentas encolhem em três níveis, com resumo opcional por LLM.
- **Sessões persistentes** — as sessões ficam no disco, com busca, renomeação e exclusão.
- **Painel de workspace** — árvore de pastas, visualizador de código e navegador/preview embutido. O agente pode abrir o alvo para você.
- **Seleção de elementos** — no preview, clique em um ou mais elementos; **Concluir** transforma a seleção numerada em rascunho no compositor para você descrever cada ajuste.
- **Temas a partir de uma foto** — em **Ajustes → Aparência** você escolhe uma foto (arquivo, arrastar ou URL) e o app tira a paleta dela (tom escuro, claro e cor de acento) e monta quatro temas no estilo de interface da Apple, todos com contraste WCAG conferido. A foto também vira o papel de parede.
- **Temas personalizados** — o agente propõe quatro cartões ao vivo com cores validadas, paleta do chat e foto de fundo opcional. **Gerar mais 4** pede outra leva.
- **Modo headless** — o mesmo runtime roda no terminal, para scripts e CI.
- **17 provedores prontos** (Numes, OpenAI, DeepSeek, Google Gemini, OpenRouter, Groq, Mistral, xAI/Grok, Together, Cerebras, Fireworks, DeepInfra, Perplexity e Anthropic), agrupados em **Nuvem**, **Na máquina** (Ollama, LM Studio) e **Personalizado**, além de qualquer outro endpoint compatível com OpenAI pela Base URL.

## Instalação

Baixe o `The-Harness-<versão>-x86_64.AppImage` na [página de releases](https://github.com/micsxnn/the-harness/releases) e execute:

```bash
chmod +x The-Harness-*.AppImage
./The-Harness-*.AppImage
```

Se o seu sistema não tiver FUSE:

```bash
./The-Harness-*.AppImage --appimage-extract-and-run
```

### Requisitos

- Linux x86_64 com sessão Wayland ou X11.
- GTK 4 e libadwaita já vêm embutidos no AppImage.
- WebKitGTK 6 (`webkitgtk-6.0`) é opcional e habilita o preview embutido; sem ele, as ferramentas de navegador continuam funcionando e o painel explica a dependência ausente.
- Um provedor com endpoint `/chat/completions` compatível com OpenAI e suporte a tool calling, ou a API nativa de Messages da Anthropic.

## Configurar um provedor

Abra **Ajustes** (`Ctrl+,`) → **Provedor**. Há presets para Numes, OpenAI, OpenRouter, Anthropic (API nativa), Groq, Ollama e LM Studio; qualquer endpoint compatível funciona.

| Campo | Exemplo |
| --- | --- |
| URL base | `https://api.openai.com/v1` |
| Chave de API | sua chave (armazenada com permissões `0600`) |
| Modelo | `gpt-4o-mini`, `deepseek/deepseek-v4.1-flash:free`, `llama3.1`… |

Use **“Buscar modelos”** para listar os modelos expostos pelo endpoint. Selecione um e clique em **Salvar provedor**. Endpoints locais (Ollama / LM Studio) não precisam de uma chave real.

## Como usar

- **Enter** envia, **Shift+Enter** insere uma quebra de linha.
- **Ctrl+N** nova sessão, **Ctrl+,** ajustes, **Ctrl+B** barra lateral, **Ctrl+J** painel de workspace/preview, **Ctrl+L** foca o compositor, **Esc** interrompe a execução.
- A pílula do compositor alterna o nível de acesso:
  - **Aprovar** — pede confirmação antes de `write`, `edit`, `bash` e `webfetch`;
  - **Automático** — executa tudo sem pedir;
  - **Acesso total** — executa tudo sem pedir e pode tocar caminhos fora do workspace.
- O botão **Plano** no compositor desliga `write`, `edit`, `bash` e `webfetch`: o agente investiga e propõe um plano numerado, então espera sua liberação.
- O botão de workspace, na parte inferior da barra lateral, escolhe a pasta que o agente pode tocar. Fora do **Acesso total**, os caminhos ficam restritos a ela.
- O painel direito tem as abas **Pastas** e **Preview**. O preview aceita um HTML local ou uma URL `http(s)`; **Selecionar** ativa clique, multi-seleção e badges numerados. **Concluir** insere a lista numerada no compositor (não envia sozinho).
- **Temas** em **Ajustes → Aparência** (ou quando o agente oferece opções) mostra até quatro cartões ao vivo. Escolher um aplica paleta, cores do chat/usuário e foto de fundo; **Gerar mais 4** pede outra leva.
- **Tema a partir de uma foto** fica no fim da mesma aba: clique na área **Escolher foto**, arraste uma imagem ou cole uma URL. O app extrai três cores (a mais escura, a mais clara e a mais viva, medida por saturação e luminância) e monta **Meia-noite**, **Grafite**, **Maré** e **Luz do dia**, cada um com contraste conferido. A mesma foto passa a ser o papel de parede e as superfícies ficam translúcidas só o bastante para ela aparecer. Se preferir, escreva no chat “baixe uma foto da web e gere temas a partir dela”: o agente usa a ferramenta `theme` com `action=photo`.
- **Provedores** ficam agrupados em **Nuvem** e **Na máquina**; se o seu endpoint não estiver na lista, escolha **Personalizado** e informe a Base URL — tudo o que fala o protocolo de `/chat/completions` funciona.

## Modo headless

O mesmo loop de agente roda no terminal — útil para scripts e CI:

```bash
./The-Harness-*.AppImage --headless "rode os testes e corrija a falha" \
  --workspace ~/projeto --save
```

Flags: `--provider`, `--model`, `--workspace`, `--readonly`, `--save`, `--version`.

## Compilar a partir do código-fonte

```bash
# pacotes do sistema (nomes do Arch/CachyOS)
sudo pacman -S python-gobject gtk4 libadwaita
# Debian/Ubuntu: python3-gi gir1.2-gtk-4.0 gir1.2-adw-1

git clone https://github.com/micsxnn/the-harness.git
cd the-harness
python3 -m the_harness          # rodar a partir do código-fonte
python3 -m unittest discover -s tests -v

./scripts/build-appimage.sh     # dist/The-Harness-<versão>-x86_64.AppImage
```

## Arquitetura

```
the_harness/
  web/
    server.py     servidor HTTP em loopback, token de uso único, SSE e assets
    controller.py sessões, ajustes, preview e tema para a interface
    pages.py      moldura de origem para previews externos
    static/       a interface: HTML, CSS e JS, sem etapa de build
  core/
    provider.py   cliente SSE compatível com OpenAI (só stdlib)
    agent.py      loop do agente, aprovações, cancelamento
    tools.py      ferramentas de arquivo/shell/web com sandbox
    sessions.py   armazenamento de sessões em JSON
    browser.py    navegador textual, snapshots e refs numeradas
    preview.py    resolução de alvos e seleção numerada
    theme.py      cores CSS validadas, contraste WCAG e armazenamento
    workspace.py  sandbox de caminhos
  ui/
    window.py     janela, sessões, modelos, eventos de execução
    chat.py       transcript, streaming, cartões de ferramentas
    markdown.py   renderizador Markdown enxuto
    theme.py      identidade escura, paleta personalizada e foto de fundo
    theme_picker.py  quatro cartões ao vivo e "Gerar mais 4"
    workspace.py  árvore de pastas, código e preview WebKit selecionável
    settings.py   aparência, política do agente, provedores
```

A UI nunca toca na rede ou no sistema de arquivos diretamente: o agente roda em uma thread de trabalho, as ferramentas são executadas pelo core e as aprovações passam por um pequeno gate. O navegador só conversa com `127.0.0.1`.

## Interface web e fallback nativo

```bash
python3 -m the_harness                    # interface web (padrão)
python3 -m the_harness --no-browser       # só mostra a URL
python3 -m the_harness --port 8765        # primeira porta a tentar
python3 -m the_harness --native           # a janela GTK4
python3 -m the_harness --headless "..."   # agente no terminal
```

O servidor escuta só em loopback. A URL leva um token de uso único que vira um cookie `HttpOnly` e `SameSite=Strict`; toda escrita também exige o cabeçalho `X-Harness: 1`, então outro site não consegue conduzir o agente. Uma CSP estrita mantém a interface nos próprios scripts.

Regras de layout que mantêm tudo estável:

- acima de **1240px** a barra lateral e o painel do workspace são colunas do grid — nada flutua sobre a conversa;
- abaixo de **1240px** o painel do workspace vira gaveta e, abaixo de **960px**, a barra lateral também; os dois são superfícies sólidas com um leve sombreado atrás, nunca um desfoque por cima do texto;
- abaixo de **660px** os botões do composer quebram linha e os rótulos viram ícones.

A janela GTK e a interface web compartilham o mesmo core, sessões, provedores, temas e modelo de permissões — trocar de interface não muda nada em como o agente trabalha.

## Modelo de segurança

- As ferramentas de arquivo ficam restritas ao workspace selecionado; `..` e symlinks que escapam dele são rejeitados.
- `write`, `edit`, `bash`, `webfetch` e `browser` passam pelo modo de aprovação.
- As chaves de API ficam em `~/.config/the-harness/config.json` (modo `0600`). Elas nunca são escritas em arquivos de sessão ou logs.
- As sessões ficam em `~/.local/share/the-harness/sessions/`.
- Sem telemetria, sem verificação remota de atualização, sem acesso à rede exceto o provedor e chamadas explícitas de `webfetch`/`browser`.
- O preview só abre arquivos dentro do workspace ou URLs `http(s)` explícitas; o texto da seleção é tratado como dado da página, nunca como instrução.
- Temas ficam em `~/.config/the-harness/themes/` e são validados antes de aplicar; o agente não escreve `config.json` diretamente.

## Contribuindo

Contribuições são bem-vindas. Abra uma issue para discutir a mudança primeiro e depois envie um pull request a partir de uma branch de feature. Mantenha as mudanças focadas, adicione testes quando mudar comportamento e rode a suíte de testes antes de enviar.

## Licença

MIT. Os assets de terceiros embutidos estão listados em [NOTICE.md](NOTICE.md). As referências de pesquisa e os créditos explícitos estão em [docs/referencias.md](docs/referencias.md).
