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
O The Harness implementa o leitor em Python puro (stdlib) e usa WebKitGTK apenas
para exibir a página ao usuário. Nenhuma linha do Obscura foi copiada.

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
implementação própria em JavaScript + WebKitGTK.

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
The Harness mantém as ferramentas no núcleo, mas o navegador é opcional e falha
de forma explícita quando o WebKitGTK não está instalado.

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

- **Apple HIG / macOS**: superfícies em camadas, separadores de 1px, menus
  ancorados com sombra curta, faixa de foco visível e movimento curto (120–260ms).
  Nada disso é copiado; é linguagem de interação.
- **Linear / Raycast**: menu de ações ancorado ao gatilho, itens com rótulo e
  descrição curta, marca de seleção à direita.
- **VS Code / GitHub Copilot Chat**: gavetas laterais que não empurram a coluna de
  leitura e um indicador de contexto permanente no composer.
- **Model Context Protocol (documentação de eventos)**: ideia de eventos tipados
  e reenvio a partir de um número de sequência, usada em `EventBus.since`.

### O que o The Harness escreveu sozinho

- `web/server.py`: `ThreadingHTTPServer` em loopback, token de uso único trocado
  por cookie `HttpOnly` + `SameSite=Strict`, cabeçalho `X-Harness`, SSE com
  reenvio de eventos, CSP por rota e moldura `/origin` para sites externos.
- `web/controller.py`: ponte entre o agente e a interface (estado, sessões,
  ajustes, preview, seleção, temas) sem nunca expor chaves de API.
- `web/static/`: layout em grid com colunas fixas, gavetas responsivas, menu de
  nível de acesso, medidor de contexto com cartão de detalhes, modal de
  confirmação para acesso total e renderizador de Markdown próprio.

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
- `ui/workspace.py`: árvore de pastas, visualizador de código e preview WebKit
  com overlay de seleção próprio.
- `core/preview.py`: resolução de alvos dentro do workspace e formatação da
  mensagem numerada.
- `core/theme.py`: validação de cores CSS, contraste WCAG, derivação de paleta
  e armazenamento em `~/.config/the-harness/themes/`.
- `ui/theme_picker.py`: cartões de prévia, aplicação e botão **Gerar mais 4**.
- `web/controller.py` e `web/server.py`: servidor local e ponte de estado da
  interface web, com token de uso único, SSE e esconderijo de chaves.
- `web/static/preview.js`: seleção numerada dentro do iframe em sandbox,
  conversando com a interface só por `postMessage`.
