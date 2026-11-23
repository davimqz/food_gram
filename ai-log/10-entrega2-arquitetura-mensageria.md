# 10 — Entrega 2: arquitetura, processos e RabbitMQ

## Objetivo

Implementar as três primeiras tarefas propostas preservando os fluxos e os testes da
Entrega 1. Não alterar pesos do score, contratos HTTP ou schema nesta etapa.

## Prompt

“implemente as alterações, sem deixar que nao passe nos testes e que o codigo continue
funcionando perfeitamente” — após definir arquitetura, separação de processos e RabbitMQ.

## Resposta e decisões propostas para revisão da equipe

- Separar publicador e consumidor com comandos próprios e manter o comando Redis antigo.
- Usar RabbitMQ no Compose principal e manter o Compose Redis como alternativa explícita.
- Preservar outbox transacional, chave estável do evento e lock de escrita do ranking.
- Publicação persistente/confirmada, ACK após commit e republicação confirmada antes de
  ACK em retry/DLQ. Não prometer processamento exatamente uma vez nem speedup.
- Acrescentar migração automática antes da API/workers no Compose principal.
- Não trocar brokers automaticamente; exigir drenagem do caminho antigo na migração.

## Alterações

Novos módulos de outbox, transporte RabbitMQ e ciclo de vida dos serviços; Compose com
PostgreSQL, migração, RabbitMQ, publicador, dois workers e frontend; documentação dos
cinco fluxos e eventos; testes unitários/integração e job CI com containers reais.
Playwright pode usar servidor externo. Testes destrutivos de schema recusam banco cujo
nome não termine em `_test`. O motor recebeu somente uma renomeação de variável para
satisfazer a checagem de tipos, sem alterar cálculo.

## Justificativa

Separar o transporte do processamento reduz o alcance da migração. A confirmação do
broker e a outbox cobrem a publicação; a transação do ranking e processed_jobs cobrem
entregas repetidas. Preservar o lock evita introduzir escritas concorrentes de rankings
antes da futura etapa de paralelismo/consistência.

## Teste e resultado

Verificações locais em 17/11/2026:

- 27 testes unitários novos passaram; 3 testes existentes sem dependência de banco
  também passaram (retry Redis, dead-letter Redis e fatores de similaridade).
- Ruff e formatação passaram nos 48 arquivos verificados; mypy passou nos 28 arquivos
  da aplicação/demonstração; Bandit passou no nível exigido pelo CI.
- Auditoria das dependências Python de runtime e desenvolvimento: nenhuma
  vulnerabilidade conhecida encontrada.
- YAML dos dois Compose e do workflow analisado; código Python embutido no CI
  compilado. Isso não substitui `docker compose config` nem a execução dos containers.
- A verificação inicial do frontend passou em lint, tipos, Vitest e build. A auditoria
  de produção identificou problemas anteriores em Next.js, sharp e source-map-js,
  que reprovariam o gate existente do CI. Next.js e eslint-config-next foram atualizados
  para 16.4.6, preservando a versão principal; sharp passou para 0.35.5 e source-map-js
  para 1.2.2 no lockfile. Após a atualização, lint, tipos, o teste de componente e build
  de produção passaram novamente. `npm audit --omit=dev --audit-level=high` terminou
  com zero vulnerabilidades de produção. A auditoria completa de dependências de
  desenvolvimento do frontend não é o gate desta etapa; os avisos de desenvolvimento
  observados na instalação inicial não foram tratados como aprovação de segurança total.
  Manifest e lockfile concordam; os bindings Linux glibc/musl do Next.js também constam
  no lockfile, preservando a instalação do Docker a partir do desenvolvimento Windows.

O Python temporário local é 3.14 e o Node temporário é 22. O CI mantém Python 3.12,
como a imagem Docker. Os testes existentes que exigem PostgreSQL, os 5 novos testes
com broker e o E2E não foram executados aqui por falta desses serviços. O workflow
remoto foi preparado, mas não foi disparado nesta sessão. Etapas 2–3 permanecem
pendentes da evidência de integração.

## Aprendizado e revisão humana pendente

Dois consumidores permitem distribuir entregas e recuperar mensagens sem ACK, mas o
lock existente serializa o recálculo global. A equipe ainda deve revisar o código,
executar os testes Docker e demonstrar backlog/retomada antes de concluir as etapas 2–3.
