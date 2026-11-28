# Roadmap

## Entrega 1 — Arquitetura + protótipo single-node com concorrência local

Escopo desta entrega: sistema rodando em uma máquina só (Docker Compose), com os 5 fluxos
do MVP funcionando e concorrência local (likes, reviews, feed) tratada de propósito, não
por acidente. Distribuição entre múltiplos nós, deploy e tolerância a falhas ficam para
entregas futuras — não fazem parte do escopo aqui.

- [x] **Etapa 1 — Infra base**
  `infra/docker-compose.yml` com Postgres e Redis subindo localmente; `.env.example`.
  Sem código de aplicação ainda, só a fundação pra rodar tudo em uma máquina.

- [x] **Etapa 2 — Modelagem de dados**
  Schema do Postgres: usuários, restaurantes, avaliações, likes, follows, listas. Migração
  inicial (Alembic). Constraints que já previnem concorrência ruim de cara (UNIQUE em
  like duplicado, por exemplo).

- [x] **Etapa 3 — Backend: usuários e restaurantes**
  FastAPI subindo, CRUD de usuário e restaurante, `GET /restaurants`,
  `GET /restaurants/{id}`. Sem autenticação de verdade ainda — só o suficiente pra ter
  usuário identificável.

- [x] **Etapa 4 — Backend: avaliações e diário**
  `POST /reviews`, cálculo de média do restaurante com update atômico
  (`UPDATE ... SET rating = ...`, não ler-calcular-escrever). Diário pessoal
  (`GET /users/{id}/reviews`).

- [x] **Etapa 5 — Social: follow, like, feed**
  `POST /follow`, `POST /restaurants/{id}/like` com UNIQUE constraint contra clique
  duplo, `GET /users/{id}/feed`. Ponto central de concorrência da entrega — like
  concorrente é o caso que vai para a demonstração. Operações de follow/like são
  idempotentes; o contador de likes usa update atômico e foi validado com requisições
  concorrentes de usuários distintos e do mesmo usuário.

- [x] **Etapa 6 — Frontend mínimo**
  Next.js consumindo os endpoints acima: login simples, lista de restaurantes, tela de
  avaliação, feed. O login é uma seleção de identidade explicitamente não autenticada;
  leituras usam Server Components e mutações usam Server Actions. A interface possui
  estados de erro/vazio/loading e um fluxo Playwright fim a fim.

- [x] **Etapa 7 — Recommendation Engine v1**
  Score determinístico (ver `docs/architecture.md`) rodando como worker separado,
  disparado via Redis Stream depois de cada avaliação nova. A review e o evento usam
  outbox transacional; processamento é idempotente, recupera mensagens abandonadas e
  possui retry/dead-letter. `GET /recommendations` lê o ranking persistido.

- [x] **Etapa 8 — Concorrência: demonstração e correção**
  Script Locust simula likes simultâneos contra serviço inseguro isolado (perfil
  `unsafe-demo`) e a rota corrigida. A medição local com 20 usuários observou contador
  `1` vs. `20`, mantendo 20 linhas únicas nos dois casos; ver `docs/concurrency.md`.

- [x] **Etapa 9 — Testes de carga e fechamento da entrega**
  Locust cobriu cadastro/identificação, review, follow/like, feed e recomendações em
  10 usuários/30 s, 50 usuários/3 min e 100 usuários/5 min. O perfil final fez 45.764
  requisições sem falhas ou inconsistências, com p95 geral e de recomendações de 470 ms;
  resultados e revisão final estão em `docs/concurrency.md` e `ai-log/09-carga-fechamento.md`.

## Depois da Entrega 1 (não escopo agora)

Fica registrado aqui só pra não esquecer, mas nada disso entra antes da Entrega 1 fechar:
distribuir os workers em mais de um nó, deploy real (não só Docker Compose local),
tolerância a falhas (o que acontece se um worker cai no meio de um job), Taste Match e
compatibilidade entre usuários, listas compartilháveis.

## Entrega 2 — Sistema distribuído + comunicação assíncrona + paralelismo

Escopo desta entrega: os 5 fluxos do MVP da Entrega 1 continuam funcionando de ponta
a ponta, agora com serviços separados, broker de mensagens, processamento paralelo,
consistência explícita e recuperação de falhas. A meta é demonstrar os 8 critérios da
rubrica no nível **Exceeding (32/32)**, com testes e resultados reproduzíveis. Não criar
microsserviços sem necessidade nem antecipar funcionalidades fora do MVP.

**Estado em 27/11/2026:** etapas 1–8 concluídas. Faltam a revisão final dos
relatórios e do diário de IA (Etapa 9) e o ensaio e a demonstração (Etapa 10).
A validação-base das etapas 1–4 foi feita no commit `b1a3255`, pelo workflow
[Verify #45183336735](https://github.com/davimqz/food_gram/actions/runs/45183336735):
os jobs `backend`, `frontend`, `e2e` e `distributed` passaram, incluindo o Compose real,
RabbitMQ, dois consumidores, integração com broker e Playwright contra os containers.

- [x] **Etapa 1 — Revisão dos fluxos e arquitetura distribuída**
  Mapear login/identificação, restaurantes, reviews/diário, follow/like/feed e
  recomendações. Definir quais componentes ficam separados: Next.js (interface),
  FastAPI (API e regras de negócio), Postgres (dados), RabbitMQ (mensageria),
  publicador da outbox e workers de recomendação. Atualizar `docs/architecture.md`
  com todos os serviços, conexões, fluxo de eventos e justificativa de cada separação.
  Documentado também em `docs/communication.md` e `docs/execution.md`.

- [x] **Etapa 2 — Infra e execução em múltiplos serviços**
  O Compose com migrações automáticas, RabbitMQ persistente, publicador e dois
  consumidores foi construído e iniciado pelo job `distributed`. Healthchecks,
  comunicação entre containers, dois consumidores conectados e os 5 fluxos do MVP
  foram validados no CI.
  Evoluir `infra/docker-compose.yml` e `.env.example` para executar frontend, API,
  Postgres, RabbitMQ, publicador e pelo menos dois consumidores independentes.
  Configurar rede, volumes persistentes, healthchecks, dependências e inicialização
  reproduzível com `docker compose up --build`. Validar comunicação real entre os
  containers e os 5 fluxos do MVP, não apenas o diagrama. Redis fica somente se
  ainda tiver uma responsabilidade clara na arquitetura final.

- [x] **Etapa 3 — Broker e entrega confiável de mensagens**
  Publicação confirmada, ACK após commit, idempotência, retry, DLQ e redelivery foram
  validados no job `distributed` contra RabbitMQ e PostgreSQL reais. Os testes de
  integração comprovaram backlog sem consumidor, retomada após reconexão, redelivery
  sem ACK, duplicata sem efeito repetido, rollback da outbox e limite de retry com DLQ.
  Migrar os eventos de recomendação hoje enviados via Redis Stream para RabbitMQ.
  Preservar a outbox transacional da Entrega 1: gravar review + evento na mesma
  transação; publicar com confirmação do broker antes de marcar o evento como enviado.
  Configurar filas duráveis, mensagens persistentes, `manual ack` após persistir o
  resultado, retry com limite, dead-letter e consumidores idempotentes por `event_id`.
  Demonstrar fila acumulando mensagens com consumidor lento ou desligado e retomada
  sem perda nem duplicação de efeitos após reinicialização.

- [x] **Etapa 4 — Fluxos ponta a ponta com consumidores distribuídos**
  O Playwright executado pelo job `distributed` validou os 5 fluxos contra os containers
  construídos e aguardou a atualização assíncrona das recomendações via RabbitMQ antes
  de conferir o ranking persistido.
  Integrar as rotas existentes ao novo pipeline: `POST /reviews` confirma a gravação,
  a outbox publica o evento, um worker recalcula o ranking e `GET /recommendations`
  lê o resultado persistido. Manter funcionando cadastro/identificação, restaurantes,
  avaliações/diário, follow/like/feed e recomendações. Atualizar o teste Playwright
  fim a fim para cobrir o caminho completo e a atualização assíncrona do ranking.

- [x] **Etapa 5 — Paralelismo real no Recommendation Engine**
  O cálculo puro recebe um snapshot imutável e divide usuários entre processos de CPU;
  banco, advisory lock e persistência continuam no processo pai. O worker mantém um
  `ProcessPoolExecutor` reutilizável, configurável por
  `RECOMMENDATION_PROCESS_COUNT` (padrão 2). A versão sequencial e todas as versões
  paralelas produziram o mesmo digest. No lote de 240 usuários, 600 restaurantes e
  40 avaliações por usuário, a mediana caiu de 9,515 s para 2,819 s no melhor caso
  (3,375x). O ganho estabilizou após 8–12 processos. Ver `docs/parallelism.md`.

- [x] **Etapa 6 — Consistência e conflitos simultâneos**
  PostgreSQL mantém consistência forte dos dados principais com transações, constraints,
  updates atômicos e outbox. `rating_sum` inteiro passou a ser a fonte exata para a
  média, eliminando deriva de arredondamentos acumulados. Recomendações continuam
  eventualmente consistentes; cada evento recompõe o estado atual sob advisory lock,
  portanto evento atrasado não restaura um snapshot antigo. O teste integrado com dois
  consumidores executou cinco repetições de 50 usuários concorrentes e comprovou, em
  todas elas, 50 likes/reviews únicos, soma 149, média 2,98, outbox e filas drenadas,
  DLQ zero e ranking final igual à referência sequencial. Ver `docs/consistency.md`.

- [x] **Etapa 7 — Tolerância a falhas demonstrável**
  Dois cenários isolados enviaram `SIGKILL` ao consumidor que mantinha uma mensagem
  sem ACK. Antes do processamento, o sobrevivente processou o redelivery; depois do
  commit e antes do ACK, reconheceu a duplicata sem repetir efeitos. Ambos terminaram
  com outbox/fila drenadas, DLQ vazia, um job, ranking correto e dois consumidores.
  Ver `docs/fault-tolerance.md` e `docs/evidence/stage7/latest/`.

- [x] **Etapa 8 — Benchmark e análise de gargalos**
  O benchmark isolado executou 40/40 rodadas válidas: três cargas e cinco topologias,
  sempre com cinco repetições. Publicou latência, throughput HTTP/jobs, backlog,
  drenagem, CPU/memória, invariantes, JSON/CSV e gráficos. A análise mostrou saturação
  em 100 usuários. Com 50 usuários, 1×1 teve o maior throughput HTTP e o menor p95;
  em eventos/s, 1×4 foi a melhor topologia, sob o advisory lock global e a disputa de
  recursos do host. Ver `docs/benchmark.md`.

- [ ] **Etapa 9 — Relatórios e registro do uso de IA**
  Estado parcial: arquitetura, comunicação, execução, riscos, paralelismo, consistência,
  falha ao vivo, benchmark e registros de IA das etapas 1–8 estão documentados. Falta a
  revisão consolidada final da entrega.
  Revisar `README.md` com setup, execução, diagrama, decisões e roteiro de testes.
  Documentar arquitetura/mensageria, trecho paralelo, metodologia e interpretação do
  benchmark, modelo de consistência e teste de falha com logs. Atualizar `ai-log/`
  com prompts relevantes, sugestões aceitas/rejeitadas, correções e justificativas.
  Todo código sugerido por IA deve ser revisado e explicável pela equipe.

- [ ] **Etapa 10 — Ensaio e demonstração final**
  Preparar uma apresentação de 10 minutos com participação de toda a equipe.
  Demonstrar os 5 fluxos em serviços separados, RabbitMQ processando mensagens,
  conflito simultâneo tratado, comparação sequencial/paralela, benchmark e queda
  real de um consumidor com recuperação e logs. Ensaiar comandos, tempo de cada
  integrante e respostas sobre decisões de arquitetura, limites e trade-offs.

## Critérios de aceite — Exceeding (32/32)

- [x] **Arquitetura distribuída (4/4):** todos os fluxos funcionam entre serviços
  separados; diagrama completo e justificativa de cada responsabilidade.
- [x] **Comunicação assíncrona (4/4):** broker desacopla produtores/consumidores;
  mensagens persistem e são reprocessadas após lentidão ou reinício, sem perdas.
- [x] **Paralelismo (4/4):** tarefa pesada fica mais rápida que a versão sequencial;
  números comprovam ganho, causa e limite de escalabilidade.
- [x] **Benchmark (4/4):** métricas, ferramenta, dados, repetições e ambiente claros;
  resultados interpretados à luz da arquitetura, com gargalo identificado.
- [x] **Consistência (4/4):** modelo escolhido e justificado; atualização simultânea
  ou conflito demonstrado e resolvido corretamente.
- [x] **Tolerância a falhas (4/4):** nó/consumidor derrubado ao vivo; operação continua
  ou se recupera automaticamente, sem perda de dados e com logs.
- [ ] **Uso de IA (4/4):** diário detalhado de prompts, decisões e correções; equipe
  domina e explica todo o código, inclusive partes auxiliadas por IA.
- [ ] **Apresentação (4/4):** 10 minutos, todos os integrantes participam e respondem
  com domínio técnico às perguntas sobre o sistema.

## Depois da Entrega 2 (fora do escopo agora)

Deploy em cloud/múltiplas máquinas físicas, Taste Match e compatibilidade entre
usuários, listas compartilháveis e funcionalidades novas ficam para depois. A Entrega 2
exige serviços/processos separados e comunicação distribuída real; não exige que cada
container esteja em uma máquina física diferente.
