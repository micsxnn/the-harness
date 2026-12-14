# Referências e créditos

Este documento registra as pesquisas feitas para o navegador/preview, o painel de
workspace e o sistema de temas. A regra é simples: **ideia emprestada é creditada;
código de terceiros não é copiado**. Tudo abaixo foi consultado em 2026-12-08.

## Navegador e preview

### Obscura — `h4ckf0r0day/obscura`

- Repositório: <https://github.com/h4ckf0r0day/obscura>
- Documentação do servidor MCP: <https://github.com/h4ckf0r0day/obscura/blob/main/docs/Use-the-MCP-server.md>
- Referência de CLI: <https://github.com/h4ckf0r0day/obscura/blob/main/docs/CLI-reference.md>

O Obscura é um motor de navegador headless em Rust, com V8 e endpoint CDP, pensado
para automação e agentes. O servidor MCP expõe ferramentas como `browser_navigate`,
`browser_snapshot`, `browser_click`, `browser_fill`, `browser_evaluate`,
`browser_wait`, `browser_markdown` e `browser_close`; o modo `--slim` reduz a
lista de ferramentas para economizar contexto do modelo.

**O que o The Harness adotou:** o ciclo *abrir → snapshot legível → clicar por
referência*, com ações pequenas e previsíveis; a ideia de um modo "slim" que
devolve pouco texto ao modelo; e o espelhamento da navegação no painel do usuário.
**O que não foi usado:** o motor Rust, CDP, V8, stealth/proxy e o servidor MCP.
O The Harness implementa o leitor em Python puro (stdlib) e exibe o preview num
iframe isolado servido pelo próprio app web. Nenhuma linha do Obscura foi copiada.

### Lightpanda — `lightpanda-io/browser`

- Repositório: <https://github.com/lightpanda-io/browser/>
- Site: <https://lightpanda.io/>
- Modo agente: <https://lightpanda.io/docs/usage/agent>

Navegador headless escrito em Zig, "do zero para agentes", com modo agente em que
as ferramentas rodam no mesmo processo do navegador. Serviu de referência para a
decisão de manter o navegador do agente **leve e textual**, sem baixar Chromium,
e para separar claramente "ler a página" de "mostrar a página".

### agent-browser — `vercel-labs/agent-browser`

- Repositório: <https://github.com/vercel-labs/agent-browser/>
- Snapshots: <https://agent-browser.dev/snapshots>
- Referências de refs: <https://github.com/vercel-labs/agent-browser/blob/4572acf0/skill-data/core/references/snapshot-refs.md>

A ideia central é um snapshot compacto da árvore de acessibilidade com refs
estáveis (`@e1`, `@e2`) para clicar. O The Harness usa refs numeradas (`[1]`,
`[2]`) e invalida a lista a cada navegação — a mesma lição de que **refs não
sobrevivem a uma mudança de página**.

### OpenCode — preview e seleção de elementos

- Issue de referência: <https://github.com/anomalyco/opencode/issues/20543>
- Projeto: <https://github.com/anomalyco/opencode>

A issue descreve um preview de design no desktop com inspeção do elemento até o
código-fonte. O The Harness não usa o código do OpenCode; adota a experiência de
selecionar elementos visualmente no preview e transformar a seleção em uma
mensagem numerada para o agente. O overlay, os badges e o botão **Concluir** são
implementação própria em JavaScript no app web, dentro de um iframe isolado.

## Harness e agentes de código estudados

Estes projetos foram lidos como referência de arquitetura. Nem tudo foi adotado;
a coluna "uso" diz o que realmente entrou no The Harness.

### OpenHands / software-agent-sdk

- Eventos: <https://docs.openhands.dev/sdk/arch/events>
- SDK: <https://github.com/OpenHands/software-agent-sdk>
- Artigo: <https://arxiv.org/abs/2511.03690>

Referência para tratar a conversa como uma sequência de eventos tipados e para
separar o runtime do agente da interface. **Uso:** os eventos de UI do The Harness
(`browser_open`, `preview_open`, `theme_options`, `theme_apply`) seguem essa
ideia de eventos pequenos e serializáveis.

### Aider — repo map

- Documentação: <https://aider.chat/docs/repomap.html>
- Código: <https://github.com/Aider-AI/aider/blob/main/aider/repomap.py>
- Artigo: <https://aider.chat/2023/10/22/repomap.html>

Referência para dar ao modelo um mapa do repositório sem despejar todos os
arquivos. **Uso:** o painel de pastas do The Harness é para o usuário; o agente
continua usando `glob`, `grep` e `read` sob demanda. O mapa por tree-sitter do
Aider não foi incorporado (o núcleo é stdlib-only).

### Cline — loop de ferramentas

- Ferramentas: <https://github.com/cline/cline/blob/main/docs/tools-reference/all-cline-tools.mdx>
- SDK: <https://github.com/cline/cline/tree/main/sdk>

Referência de como descrever ferramentas com schemas claros e devolver resultados
grandes de forma controlada. **Uso:** os schemas de `browser`, `preview` e
`theme` foram escritos no mesmo estilo compacto das ferramentas existentes.

### SWE-agent — Agent-Computer Interface

- Artigo: <https://arxiv.org/abs/2405.15793>
- Repositório: <https://github.com/SWE-agent/SWE-agent>

Referência para a noção de que a interface da ferramenta é parte do desempenho do
agente: mensagens curtas, refs estáveis e erros acionáveis. **Uso:** mensagens de
erro do navegador dizem qual ref não existe e como obter uma nova lista.

### Goose — extensões via MCP

- Repositório: <https://github.com/aaif-goose/goose>
- Extensões: <https://goose-docs.ai/docs/tutorials/custom-extensions/>

Referência de arquitetura extensível por ferramentas externas. **Uso:** o
The Harness mantém as ferramentas no núcleo; o preview é um iframe isolado e
não exige WebKitGTK.

## Temas e referências visuais

### Super Mario

- Paleta de marca: <https://brandpalettes.com/super-mario-logo-colors/>
- Paleta de personagens: <https://whatcoloristhis.com/game-colors/mario-colors/>
- Ficha de cores: <https://colorcodeguide.com/official/super-mario>

Cores usadas como exemplo de "tema de jogo": azul `#009BD9`, amarelo
`#FCCF00` e vermelho `#E62310`. São referências de cor, não assets. Mario é
marca da Nintendo; o The Harness não é afiliado nem distribui imagens ou fontes
da Nintendo. O tema é montado pelo agente com cores e, se o usuário fornecer,
uma imagem de fundo própria.

### OpenCode — estética de preview

A issue citada acima também serviu de referência para a hierarquia visual do
painel: barra de endereço discreta, preview ocupando o espaço e seleção com
destaque claro. A implementação CSS é original.

### Interface da Apple — temas a partir de uma foto

- Human Interface Guidelines, cor: <https://developer.apple.com/design/human-interface-guidelines/color>
- HIG, materiais e profundidade: <https://developer.apple.com/design/human-interface-guidelines/materials>
- HIG, modo escuro: <https://developer.apple.com/design/human-interface-guidelines/dark-mode>
- Wallpaper e "tint" das superfícies: <https://support.apple.com/guide/mac-help/change-the-desktop-picture-mchlp1193/mac>

O que foi estudado: como a Apple organiza uma paleta em torno de **uma imagem** —
tons neutros derivados do fundo, o acento usado com parcimônia, superfícies em
camadas com material translúcido e um véu que garante contraste do texto sobre o
papel de parede, tanto no modo claro quanto no escuro.

**O que o The Harness adotou:** seis "plantas" de tema (`meia-noite`, `grafite`,
`maré`, `luz`, `papel`, `vinho`) em `core/theme_photo.py`. Cada uma recebe a
paleta extraída da foto (`dark`, `light`, `vivid`, `average`) e decide quanto de
cada tom entra nas superfícies — no tema claro o branco domina e a foto entra
como tinta de 6 a 14%, para uma foto quente não virar um rosa berrante.
**O que não foi usado:** nenhum asset, fonte, ícone ou código da Apple. Cores e
proporções foram calculadas aqui e conferidas com a mesma fórmula de contraste
WCAG já usada em `core/theme.py`. Apple e macOS são marcas da Apple Inc.; o The
Harness não é afiliado a ela.

### Decodificação de PNG em biblioteca padrão

- Especificação do PNG (W3C): <https://www.w3.org/TR/png-3/>
- Filtros de linha: <https://www.w3.org/TR/png-3/#9Filter-algorithms>
- Quantização por cor: <https://en.wikipedia.org/wiki/Color_quantization>

O `zlib` e o `struct` do Python já bastam para descomprimir e desfazer os filtros
0–4 de um PNG de 8 bits (tipos de cor 0, 2, 3 e 6). Foi o caminho para tirar a
paleta de uma foto sem instalar Pillow ou numpy. A escolha do acento pesa
saturação e uma faixa de luminância confortável (0,15–0,6), para um azul quase
preto ou um branco estourado não vencerem só por serem extremos.

## Interface web

A interface web (`the_harness/web/`) foi escrita do zero, sem framework e sem etapa
de build. O que veio de fora foram ideias de interação e linguagem visual, sempre
reimplementadas em HTML, CSS e JS próprios.

### Skills de design usadas (`npx skills`)

| Skill | Origem | O que inspirou |
| --- | --- | --- |
| `ui-ux-pro-max` | catálogo público de skills do [skills.sh](https://skills.sh) | escala tipográfica, paletas, pares de fonte e checklist de revisão de UI |
| `frontend-design` | catálogo público de skills do [skills.sh](https://skills.sh) | direção visual intencional, evitar o visual "template" e hierarquia de superfícies |

As skills são **guias de desenho**, não código: nenhuma linha delas foi copiada. Elas
foram usadas para decidir escala de tipografia, contraste e espaçamento; a
implementação (variáveis CSS, grid, gavetas, popovers) é original.

### Referências de interface

- **Apple HIG / macOS**: usado apenas como referência para a derivação de temas
  a partir de uma foto e para a duração curta do movimento (120–260ms). A
  interface principal é uma edição técnica independente, não um clone do macOS.
- **Linear / Raycast**: menu de ações ancorado ao gatilho, itens com rótulo e
  descrição curta, marca de seleção à direita.
- **VS Code / GitHub Copilot Chat**: gavetas laterais que não empurram a coluna de
  leitura e um indicador de contexto permanente no composer.
- **Model Context Protocol (documentação de eventos)**: ideia de eventos tipados
  e reenvio a partir de um número de sequência, usada em `EventBus.since`.
- **Endpoints dos provedores** (`config.py`): conferidos na documentação oficial de
  cada API em 2026-12-11 — <https://platform.openai.com/docs/api-reference>,
  <https://api-docs.deepseek.com>, <https://ai.google.dev/gemini-api/docs/openai>,
  <https://openrouter.ai/docs>, <https://console.groq.com/docs>,
  <https://docs.mistral.ai>, <https://docs.x.ai>, <https://docs.together.ai>,
  <https://inference-docs.cerebras.ai>, <https://docs.fireworks.ai>,
  <https://deepinfra.com/docs>, <https://docs.perplexity.ai>,
  <https://docs.anthropic.com>, <https://docs.ollama.com>,
  <https://lmstudio.ai/docs>. São só URLs e nomes de modelo públicos; cada chave
  continua sendo do usuário e fica só no `config.json` (0600).

### O que o The Harness escreveu sozinho

- `web/server.py`: `ThreadingHTTPServer` em loopback, token de uso único trocado
  por cookie `HttpOnly` + `SameSite=Strict`, cabeçalho `X-Harness`, SSE com
  reenvio de eventos, CSP por rota e moldura `/origin` para sites externos.
- `web/controller.py`: ponte entre o agente e a interface (estado, sessões,
  ajustes, preview, seleção, temas) sem nunca expor chaves de API.
- `web/static/`: O Tear — layout em grid com spool rack, urdidura de saffron,
  nós numerados, painel de padrões, gavetas responsivas, menu de nível de
  acesso, medidor de contexto com escala graduada, modal de confirmação para
  acesso total e renderizador de Markdown próprio.
- `core/theme_photo.py`: decodificador PNG próprio (zlib + struct), quantização
  por cor, escolha de acento por saturação/luminância e seis plantas de tema no
  estilo Apple; `theme` tool com `action=photo` e upload por `multipart/form-data`
  em `POST /api/theme/photo`.

### Janela nativa (0.4.0)

- **GTK4 + libadwaita**: widgets nativos, `Adw.ToolbarView`, `Adw.OverlaySplitView`,
  `Adw.PreferencesDialog`, `Adw.AlertDialog` e `Adw.AboutDialog`; o esquema escuro
  vem de `Adw.StyleManager` (`FORCE_DARK`).
- **Ícones Freedesktop**: cada glifo é um nome `*-symbolic` resolvido do tema do
  sistema, com fallback para `image-missing-symbolic`; nenhum PNG ou fonte de
  ícone é embutido.
- **PyGObject**: a ponte Python ↔ GTK4/libadwaita usada pela janela.
- **PyInstaller**: monta o bundle da release; os hooks locais para
  `gi.repository.Gtk` e `gi.repository.Gdk` existem porque o hook padrão só
  conhece GTK 3.
- **Créditos de UI**: a estrutura de três colunas, os cartões de ferramenta e o
  preview com seleção numerada vêm do design do próprio projeto. A janela GTK4
  anterior (removida em 0.3.0) serviu de base para `chat.py`, `composer.py` e
  `workspace.py`, reescritos sobre o `WebController`.

### O Tear (0.3.0)

- **Tecelagem manual / urdidura e trama**: o fio contínuo, os nós numerados, os
  spools de sessão e o shuttle do composer vêm do gesto de tecer, não de uma
  interface de terminal ou de um dashboard.
- **Índigo, madder e saffron**: corantes naturais em vez de creme/terracota ou
  vidro escuro; o linho é o chão e o índigo é a moldura.
- **Bricolage Grotesque, Source Serif 4, Archivo e JetBrains Mono**: fontes
  abertas (SIL OFL 1.1) para display, leitura, interface e aparato; nenhum asset
  foi copiado.
- **Logo oficial**: o selo do The Harness é usado no app, no favicon e no
  empty state — não um glifo substituto.

## Licenças e créditos

| Projeto | Licença (verificar no repositório) | O que foi usado |
| --- | --- | --- |
| Obscura | Apache-2.0 (ver repositório) | ideia de snapshot + refs e tools enxutas |
| Lightpanda | AGPL-3.0 (ver repositório) | direção de navegador leve para agentes |
| agent-browser | Apache-2.0 (ver repositório) | conceito de refs de snapshot |
| OpenCode | MIT (ver repositório) | experiência de preview e seleção |
| OpenHands | MIT (ver repositório) | eventos tipados de conversa |
| Aider | Apache-2.0 (ver repositório) | mapa de repositório como referência |
| Cline | Apache-2.0 (ver repositório) | estilo de schemas de ferramentas |
| SWE-agent | MIT (ver repositório) | erros acionáveis na ACI |
| Goose | Apache-2.0 (ver repositório) | extensibilidade por ferramentas |

As licenças foram conferidas na página principal de cada repositório na data da
pesquisa; em caso de divergência, vale o arquivo `LICENSE` do projeto original.

## O que é original no The Harness

- `core/browser.py`: leitor de HTML em `html.parser` + sessão com histórico,
  busca no DuckDuckGo, refs numéricas e snapshots truncados.
- `web/static/preview.js`: overlay de seleção, badges numerados e relatório da
  seleção a partir do iframe de preview.
- `core/preview.py`: resolução de alvos dentro do workspace e formatação da
  mensagem numerada.
- `core/theme.py`: validação de cores CSS, contraste WCAG, derivação de paleta
  e armazenamento em `~/.config/the-harness/themes/`.
- `web/static/app.js`: cartões de prévia, aplicação e botão **Gerar mais 4**.
- `web/controller.py` e `web/server.py`: servidor local e ponte de estado da
  interface web, com token de uso único, SSE e esconderijo de chaves.
- `web/static/preview.js`: seleção numerada dentro do iframe em sandbox,
  conversando com a interface só por `postMessage`.
