# Registro de riscos

## Atualização da Entrega 2

O Compose principal separa publicador e consumidores e usa RabbitMQ com filas,
mensagens e volume persistentes. Os riscos de perda e crescimento de dados do Redis
abaixo se referem ao Compose legado. O lock global serializa a substituição do ranking,
embora o score use processos paralelos. Um único host, banco e broker continuam sendo
pontos de falha. As evidências estão em `parallelism.md`, `consistency.md`,
`fault-tolerance.md` e `benchmark.md`.

## Referência histórica — Entrega 1

Este documento registra os riscos técnicos identificados na revisão das etapas 1–9.
O escopo atual é a Entrega 1: execução local, single-node, com identidade de
demonstração. Severidade indica o impacto caso o risco se materialize; não é uma
afirmação de que o sistema esteja falhando hoje.

## Riscos altos

### R1 — Identidade de demonstração não é autenticação

- **Evidência:** as rotas recebem `user_id` diretamente e o frontend usa apenas um
  cookie HttpOnly baseado em username (`backend/app/routers/*.py`, `frontend/lib/session.ts`).
- **Impacto:** qualquer cliente que conheça um ID pode agir em nome de outro usuário.
- **Mitigação atual:** limitação explicitamente documentada; recurso tratado como demo local.
- **Próximo passo:** adicionar autenticação real, autorização por recurso, expiração e
  rotação de sessão antes de qualquer exposição pública.
- **Status:** aceito para a Entrega 1; bloqueante para produção.

### R2 — Arquitetura single-node

- **Evidência:** PostgreSQL, RabbitMQ, API, frontend, publicador e workers rodam em um único Compose
  (`docs/architecture.md`, `infra/docker-compose.yml`).
- **Impacto:** falha da máquina interrompe todo o serviço; não há failover distribuído.
- **Mitigação atual:** processos separados e recuperação AMQP; o host continua único.
- **Próximo passo:** definir deployment multi-instância, HA, backups e testes de recuperação.
- **Status:** aberto para produção; aceito no escopo acadêmico da Entrega 2.

### R3 — Recomputação global pode virar gargalo

- **Evidência:** cada `review.created` recalcula recomendações para todos os usuários
  (`backend/app/recommendations/engine.py`), com escrita serializada por advisory lock
  (`backend/app/worker/recommendations.py`).
- **Impacto:** custo cresce com usuários, restaurantes e avaliações; reviews podem acumular atraso.
- **Mitigação atual:** worker separado, concorrência limitada, outbox e dead-letter.
  O cálculo isolado ganhou até 3,375x; o benchmark sistêmico mostrou que 1×1 teve o
  melhor throughput HTTP da carga de 50 usuários e quantificou backlog/latência.
- **Próximo passo:** substituir recomputação global por incremental/por usuário e
  reduzir a seção crítica antes de adicionar mais consumidores.
- **Status:** aceito para o MVP; monitorar antes de escalar.

## Riscos médios

### R4 — Carga local não representa capacidade de produção

- **Evidência:** os testes de 10/50/100 usuários e as 40 rodadas distribuídas usam
  Docker Compose local e um único nó (`docs/concurrency.md`, `docs/benchmark.md`).
- **Impacto:** latências e throughput não garantem comportamento em rede, réplicas ou dados reais.
- **Mitigação atual:** resultados rotulados como locais; ambiente e versões registrados;
  invariantes verificadas diretamente em PostgreSQL e RabbitMQ.
- **Próximo passo:** repetir em ambiente representativo, com limites de CPU, memória, rede e dados.
- **Status:** aberto, não bloqueante para a Entrega 1.

### R5 — Durabilidade e crescimento de dados operacionais

- **Evidência:** o Redis não possui volume persistente no Compose; `outbox_events`,
  `processed_jobs` e Redis Streams também não têm política geral de retenção.
- **Impacto:** recriar o Redis pode perder uma mensagem já publicada e ainda não
  processada; os dados operacionais também podem crescer sem limite.
- **Mitigação atual:** se a publicação falhar, o evento permanece pendente na outbox;
  jobs repetidos são idempotentes e a carga de teste remove dados temporários.
- **Próximo passo:** antes de produção, definir persistência e recuperação do Redis,
  retenção/arquivamento, métricas de backlog e alertas de dead-letter.
- **Status:** aberto, não bloqueante para a Entrega 1 single-node.

### R6 — Cobertura de frontend ainda é pequena

- **Evidência:** há teste de componente e Playwright, mas pouca cobertura específica de Server Actions
  e estados de erro.
- **Impacto:** regressões de UX podem chegar ao usuário sem detecção.
- **Mitigação atual:** lint, typecheck, build, Vitest e E2E no CI.
- **Próximo passo:** testar login, validação, falha da API, follow, like e estados loading/empty/error.
- **Status:** aberto.

### R7 — Falhas de operação e observabilidade

- **Evidência:** existem logs básicos e healthchecks, mas não métricas, tracing ou alertas de backlog.
- **Impacto:** degradações e falhas intermitentes podem ser descobertas tarde.
- **Próximo passo:** métricas de API/worker, correlação request/job, alertas e runbooks.
- **Status:** aberto.

## Riscos baixos / dívida técnica

### R8 — Tratamento de erro inconsistente no frontend

- **Evidência:** algumas ações retornam `ActionState`, enquanto `likeAction` propaga a exceção
  (`frontend/app/actions.ts`).
- **Impacto:** feedback de erro de like pode ser menos amigável.
- **Próximo passo:** padronizar o contrato de erro e adicionar teste E2E.
- **Status:** aberto, baixa prioridade.

### R9 — Escopo de domínio ainda incompleto

- **Evidência:** listas aparecem no modelo, mas não há fluxo completo de listas, comentários,
  notificações ou Taste Profile materializado.
- **Impacto:** funcionalidades da visão do produto ainda não estão disponíveis.
- **Mitigação atual:** explicitamente fora da Entrega 1.
- **Próximo passo:** priorizar em entrega posterior com contratos e migrações próprias.
- **Status:** aceito como escopo futuro.

## Verificações realizadas

O fechamento da etapa 9 registrou Ruff, mypy, Alembic, pytest, Bandit, `pip-audit`,
`npm audit`, build, E2E, Compose e testes de carga. Não foram encontrados findings de
alta severidade nesses gates. Isso reduz risco conhecido, mas não substitui autenticação,
teste distribuído, observabilidade ou revisão de segurança de produção.
