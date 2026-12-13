# The Harness — Edição Técnica (design)

Data: 2026-12-12
Status: aprovado por delegação do usuário (“design totalmente novo, o mais bonito possível; UI totalmente web; a GTK pode ser apagada”)

## Intenção

Transformar o The Harness em um app **totalmente web** — servido pelo próprio
Python em `127.0.0.1` — e substituir o mundo visual de vidro escuro por uma
**edição técnica**: papel frio, grafite, cobalto, réguas de 1px e uma margem
com chaves. O app deve parecer um instrumento editorial de precisão, não um
dashboard de IA.

## Por que

O produto é um runtime de agente local: ferramentas reais, permissões
explícitas, sessões que persistem. A interface precisa transmitir **confiança,
calma e legibilidade** — não espetáculo. O visual atual (glass, gradiente,
azul/violeta, Inter não carregada) é o padrão da categoria e não comunica a
ideia de “livro de trabalho” que o produto merece.

## Direção escolhida

**Edição Técnica.** Uma edição de engenharia bem composta, aberta numa mesa
de trabalho: duas vozes tipográficas (serifa de leitura + grotesca de
interface e display), uma terceira para o aparato (mono), três valores de cor
e uma única régua cobalto.

- **Papel frio:** `#E9EDF1`; superfícies `#F4F6F8` / `#E1E6EB`; grafite
  `#101418`; secundário `#4E5862`; linhas `#C7CFD7` / `#AAB4BE`.
- **Cobalto:** `#1D4ED8` (texto/links/preenchimento); texto sobre cobalto
  `#FFFFFF`.
- **Noturna:** `#0D1117`, superfícies `#141B23` / `#0F151C`, texto `#E8EEF5`,
  cobalto `#6EA8FF`.
- **Tipografia:** Source Serif 4 (leitura), Archivo (interface, display e small
  caps), JetBrains Mono (código, caminhos, números tabulares).
- **Forma:** raio 0, bordas completas de 1px, sombras com deslocamento e blur
  suave; sem vidro, sem gradiente, sem brilho.
- **Assinatura — o ruling engine:** margem de chaves com números e detentes
  quadrados; uma régua vertical contínua liga as entradas; o estado
  “executando” desenha uma régua cobalto; foco imprime colchetes; o medidor de
  contexto é uma escala graduada impressa.

## Layout

- **≥1280px:** índice de sessões (244px) · conversa (1fr, medida de 72ch com
  margem de 40px) · aparato/workspace (400px); barra superior de 56px;
  compositor fixo.
- **960–1280px:** o aparato vira gaveta sólida; a conversa mantém a medida.
- **660–960px:** o índice também vira gaveta; a barra superior compacta.
- **<660px:** compositor quebra em duas linhas; rótulos viram ícones; margem
  de chaves 28px; nenhum scroll horizontal.

## Componentes

- Sessões: linhas com número de chave, título em grotesca e subtítulo em small
  caps; ativa com detente cobalto preenchido; ações visíveis no foco/hover.
- Conversa: usuário em nota pautada com borda completa; agente em texto
  serifado; cada entrada recebe uma chave na margem.
- Ferramentas: `details` com borda completa, cabeçalho monoespaçado, estado
  impresso, corpo em bloco de código escuro.
- Aprovação: prova com moldura vermelha, argumentos em mono e três botões
  impressos.
- Ajustes: manual em duas colunas, títulos serifados, campos pautados,
  provedores como diretório.
- Vazio: página de título com “O que vamos construir?”, lista numerada de
  sugestões e colofão local-first.

## Movimento

Uma única gramática: réguas que se desenham (240ms,
`cubic-bezier(.2,.8,.2,1)`), cursor de streaming como bloco cobalto piscando,
gavetas em 180ms, foco em 120ms. `prefers-reduced-motion` remove tudo. Nada
de entrada repetida a cada delta de streaming.

## Acessibilidade

WCAG AA, foco visível de 2px, alvos de 44px no toque, rótulos ARIA, marcos
semânticos, contraste de texto e placeholders ≥4.5:1, escala tabular para
números, seleção/caret/scrollbar no tom do papel.

## O que sai

- Toda a UI nativa GTK4/libadwaita (`the_harness/ui/`), o caminho `--native`,
  os ícones PNG legados e as dependências de build do GTK.
- O visual de vidro/gradiente, os raios grandes, a fonte declarada e não
  carregada, os “eyebrows” decorativos e o creme/terracota genérico de IA.

## O que fica

- O core, o servidor, o controlador, as sessões, os provedores, as permissões,
  o modo plano, o workspace/preview, os temas e o headless.
- A promessa local-first e o modelo de segurança.

## Riscos

- Serifa em uma ferramenta de trabalho pode parecer literária demais; ela fica
  restrita ao texto da conversa, enquanto a estrutura, os títulos e os
  controles são de grotesca. Mitigação: medida de 72ch, corpo 16–17px e
  contraste alto.
- O ruling engine pode virar ruído; ele só aparece em margens, foco e estado
  de execução.
- Migrar todas as classes do JS sem quebrar comportamento; mitigação: manter
  IDs e classes existentes, reescrever só a camada visual e testar os fluxos.
