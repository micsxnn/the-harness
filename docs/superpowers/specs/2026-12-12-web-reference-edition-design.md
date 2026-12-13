# The Harness — O Tear (design)

Data: 2026-12-12
Status: aprovado por delegação do usuário (“ui que ninguém nunca viu antes”; “não vai manter ele feio assim”)

## Intenção

Transformar o The Harness em um app **totalmente web**, empacotado para
desktop, e substituir o visual de edição técnica por um mundo têxtil:
**O Tear**. A conversa é tecido; cada ferramenta é um nó; as sessões são
spools; o composer é um shuttle. O app deve ser imediatamente reconhecível e
não se parecer com nenhum harness de código.

## Por que

O produto é um runtime de agente local: ferramentas reais, permissões
explícitas, sessões que persistem. A interface precisa transmitir **calma,
controle e ofício** — e ao mesmo tempo ter uma identidade que ninguém copia de
um template. O vidro escuro anterior e a edição técnica clara eram seguros
demais. O tear dá nome, gesto e matéria ao trabalho do agente.

## Direção escolhida — O Tear

- **Matéria:** linho cru, indigo profundo, madder e saffron. A barra lateral, a
  barra superior e o composer são indigo; o fio da conversa e o painel de
  padrões são linho e seda tingida.
- **Paleta clara:** linho `#E2E3D9`; indigo `#1B1F3B`; painel `#E6D8BC`;
  superfície `#F5EFE2`; tinta `#1C1812`; madder `#A63A2B`; saffron `#D99A2B`;
  teal `#245C55`; plum `#5B2A4E`.
- **Paleta noturna:** `#14172B`, `#0E1122`, `#1D2240`, `#1A1E38`, texto
  `#F1E7D4`, madder `#E0604A`, saffron `#E8B54C`, teal `#63C7B8`.
- **Tipografia:** Bricolage Grotesque para display e títulos; Source Serif 4
  para leitura; Archivo para controles; JetBrains Mono para código e medidas.
- **Assinatura:** uma urdidura de saffron com quatro fios corre pela conversa;
  cada entrada é um **nó numerado** de 24px com anel de corante; as sessões são
  **spools**; o composer é um **shuttle** indigo que atravessa o fio enquanto o
  agente trabalha. A logo oficial é o selo da marca, não um glifo substituto.
- **Forma:** cantos de 4–8px, sombras com deslocamento, bordas completas;
  nenhum vidro, nenhum gradiente decorativo, nenhum card de ícone+título+texto.
- **Textura:** o linho é o fundo; o painel é uma folha de padrão; a ilustração
  do vazio é um tear desenhado em linhas.

## Layout

- 1440×900: spool rack de 268px · conversa de 72ch com margem de urdidura de
  64px · painel de padrões de 420px; barra superior de 64px; composer fixo.
- O composer começa na mesma medida da conversa; a margem esquerda de 64px é a
  margem da urdidura.
- 1240px: o painel vira gaveta sólida com véu indigo de 16%; 960px: o rack
  também vira gaveta; 660px: o composer quebra, a margem cai para 40px e os
  rótulos viram ícones.
- Sem scroll horizontal em 1440, 1000, 800 e 375px.

## Componentes

- **Sessões:** linhas com spool colorido, título em Bricolage, subtítulo em
  small caps; ativa com anel saffron e superfície clara.
- **Conversa:** notas do usuário em indigo com costura saffron; texto do agente
  em serifa sobre linho; cartões de ferramenta em teal, código em indigo;
  aprovação em moldura madder.
- **Composer:** shuttle indigo, texto em seda, pílula de acesso, modo plano,
  régua de contexto graduada, envio madder.
- **Painel:** folha de padrão com abas Arquivos/Preview, árvore com fios de
  indentação, code slab e preview em iframe isolado.
- **Ajustes:** livro de padrões com trilho indigo, campos pautados, diretório de
  provedores e cartões de tema como amostras de tecido.
- **Vazio:** placa de tear com cinco fios, três tramas e um shuttle, a logo
  oficial e a pergunta “O que vamos tecer?”.

## Movimento

Uma gramática: a urdidura fica parada; os nós entram com o conteúdo; o shuttle
atravessa o composer a cada execução (traço de 240ms, varredura de 2,4s);
gavetas em 200ms; hover/foco em 120–160ms. O cursor de streaming é um bloco
saffron. Cartões abertos e scroll sobrevivem aos re-renders. `prefers-reduced-motion`
desliga o shuttle e a varredura.

## Acessibilidade

WCAG AA: texto 13.7:1, muted 6.8:1, muted-2 5.7:1, madder 5.0:1, saffron sobre
indigo 6.6:1. Foco de 2px, alvos de 44px no toque, rótulos ARIA, marcos
semânticos, seleção/caret/scrollbar no tom do linho, numerais tabulares.

## O que sai

- Toda a UI nativa GTK4/libadwaita, o caminho `--native` e os assets de ícone
  legados.
- O visual de vidro, os raios grandes, os gradientes, os “eyebrows” e a paleta
  creme/grafite/cobalto da edição técnica anterior.
- O screenshot antigo com a árvore de arquivos pessoais.

## O que fica

- Core, servidor, controlador, sessões, provedores, permissões, modo plano,
  workspace/preview, temas (inclusive foto) e headless.
- A promessa local-first e o modelo de segurança.

## Riscos

- A metáfora têxtil pode virar figurino; mitigação: a conversa continua uma
  coluna de leitura padrão, e os controles são componentes web comuns.
- O linho + indigo pode ficar pesado; mitigação: superfícies de seda claras,
  saffron só em fios e estados, madder só em ações.
- Migrar classes do JS sem quebrar comportamento; mitigação: preservar IDs e
  classes, reescrever a camada visual e testar os fluxos.
