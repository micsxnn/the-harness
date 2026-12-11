# Frontend do PR #1 e release 0.2.0 — design

## Intenção

O PR #1 entrega um núcleo de agente muito mais capaz (permissões `ask/auto/full`,
modo plano, `todo`, compactação de contexto, provider Anthropic nativo), mas a
interface só expõe uma parte disso: eventos de contexto e `usage` são emitidos e
ignorados, o plano da tarefa aparece como mais um cartão de ferramenta, e as
configurações não sabem escolher o tipo de API nem o orçamento de contexto.
O objetivo é fechar essa lacuna e publicar uma release 0.2.0 com um único
AppImage.

## Objetivos

- Painel de plano persistente, alimentado pela ferramenta `todo`, com progresso
  e restauração ao reabrir a sessão.
- Avisos discretos no transcript para `context_compacted`, `context_summarized`
  e `context_retry`.
- Medidor de contexto no composer (tokens de entrada da última chamada contra o
  orçamento do provedor), com estado de alerta acima de 80%.
- Configurações do provedor com `kind` (OpenAI-compatível / Anthropic nativa) e
  `context_budget` (0 = padrão).
- Corrigir os dois bugs bloqueantes da review: sumarização incondicional e
  papéis não alternados no payload Anthropic.

## Não-objetivos

- Redesenhar a interface existente ou trocar o toolkit.
- Adicionar janela de histórico de contexto ou edição de memória.
- Mudar o formato das sessões salvas.

## Restrições

- Python 3.12, GTK4 4.14 + libadwaita 1.5, sem dependências novas.
- Textos de interface em português, como o resto do app.
- O histórico salvo nunca é alterado pela compactação; só a cópia enviada.
- Release com um único asset: `The-Harness-0.2.0-x86_64.AppImage`.

## Abordagens consideradas

1. **Painel fixo acima do composer** — o plano fica sempre visível enquanto o
   agente trabalha, sem disputar espaço com o transcript. Escolhida: é o lugar
   onde o usuário já olha para escrever e ver o estado da execução.
2. **Cartão dentro do transcript** — simples, mas o plano rola para fora da tela
   e se perde entre ferramentas. Rejeitada.
3. **Seção na sidebar** — cabe muita informação, mas briga com a lista de
   sessões e fica longe do composer. Rejeitada.

Para os avisos de contexto, um banner informativo no próprio transcript foi
preferido a toasts: o evento é parte da conversa e precisa ficar registrado.

## Decisões

- O app tem **identidade escura própria** (`FORCE_DARK`, base Adwaita), sem herdar o tema do
  desktop (Mint-Y quebrava a recoloração e vazava bordas). A paleta vive em `ui/theme.py`.
- Ícones Lucide são pré-renderizados em PNG para nove cores em `ui/palette.py` e
  escalados em runtime; nada depende de símbolo recolhido pelo tema.
- Botões de janela são três círculos de 13 px, alinhados, com glifos brancos; superfícies
  usam preenchimento e cantos contínuos, sem contorno de 1 px.
- O painel lê os argumentos da chamada `todo` (JSON) e mantém só o plano mais
  recente da sessão. Ao reabrir, o último `todo` do histórico é reprocessado.
- O medidor usa `usage.prompt_tokens` (OpenAI) ou `usage.input_tokens`
  (Anthropic) e o `context_budget_for(provider)`; some quando não há medição.
- `kind` e `context_budget` são campos do provedor, editáveis na janela de
  ajustes; provedores antigos continuam abrindo sem migração.
- Correções de backend entram com testes antes (TDD), como o restante do PR.

## O que fica para o construtor

- Nomes exatos de CSS, espaçamentos e microcopy, seguindo os tokens de
  `the_harness/ui/theme.py`.
- Como agrupar visualmente os dois novos campos do provedor.
