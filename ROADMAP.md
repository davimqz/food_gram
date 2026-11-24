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

- [x] **Etapa 1 — Revisão dos fluxos e arquitetura distribuída**
  Mapear login/identificação, restaurantes, reviews/diário, follow/like/feed e
  recomendações. Definir quais componentes ficam separados: Next.js (interface),
  FastAPI (API e regras de negócio), Postgres (dados), RabbitMQ (mensageria),
  publicador da outbox e workers de recomendação. Atualizar `docs/architecture.md`
  com todos os serviços, conexões, fluxo de eventos e justificativa de cada separação.
  Documentado também em `docs/communication.md` e `docs/execution.md`.

- [ ] **Etapa 2 — Infra e execução em múltiplos serviços**
  Implementação preparada: Compose com migrações automáticas, RabbitMQ persistente,
  publicador e dois consumidores. Conclusão depende de executar o job `distributed`
  do CI ou a validação Docker descrita em `docs/execution.md`.
  Evoluir `infra/docker-compose.yml` e `.env.example` para executar frontend, API,
  Postgres, RabbitMQ, publicador e pelo menos dois consumidores independentes.
  Configurar rede, volumes persistentes, healthchecks, dependências e inicialização
  reproduzível com `docker compose up --build`. Validar comunicação real entre os
  containers e os 5 fluxos do MVP, não apenas o diagrama. Redis fica somente se
  ainda tiver uma responsabilidade clara na arquitetura final.

- [ ] **Etapa 3 — Broker e entrega confiável de mensagens**
  Implementação e testes adicionados: publicação confirmada, ACK após commit,
  idempotência, retry, DLQ e redelivery. A validação com broker real e a demonstração
  de backlog/retomada ainda precisam ser executadas antes de marcar esta etapa. Não
  confundir os testes unitários locais com evidência de execução distribuída.
  Migrar os eventos de recomendação hoje enviados via Redis Stream para RabbitMQ.
  Preservar a outbox transacional da Entrega 1: gravar review + evento na mesma
  transação; publicar com confirmação do broker antes de marcar o evento como enviado.
  Configurar filas duráveis, mensagens persistentes, `manual ack` após persistir o
  resultado, retry com limite, dead-letter e consumidores idempotentes por `event_id`.
  Demonstrar fila acumulando mensagens com consumidor lento ou desligado e retomada
  sem perda nem duplicação de efeitos após reinicialização.

- [ ] **Etapa 4 — Fluxos ponta a ponta com consumidores distribuídos**
  Integrar as rotas existentes ao novo pipeline: `POST /reviews` confirma a gravação,
  a outbox publica o evento, um worker recalcula o ranking e `GET /recommendations`
  lê o resultado persistido. Manter funcionando cadastro/identificação, restaurantes,
  avaliações/diário, follow/like/feed e recomendações. Atualizar o teste Playwright
  fim a fim para cobrir o caminho completo e a atualização assíncrona do ranking.

- [ ] **Etapa 5 — Paralelismo real no Recommendation Engine**
  Escolher um lote suficientemente pesado de cálculo de scores da recomendação.
  Comparar a implementação sequencial com paralelização por processos (adequada a
  trabalho de CPU em Python), usando a mesma entrada e verificando resultados iguais.
  Medir tempos com 1, 2, 4 e mais workers/processos conforme os recursos disponíveis;
  calcular `speedup = T_sequencial / T_paralelo`. Explicar o ganho e seu limite
  (overhead, divisão de trabalho, CPU ou acesso ao banco). Não contar apenas vários
  consumidores da fila como prova de paralelismo computacional.

- [ ] **Etapa 6 — Consistência e conflitos simultâneos**
  Adotar consistência forte para os dados principais no Postgres (reviews, likes,
  follows e outbox), por meio de transações, constraints e updates atômicos.
  Recomendações são uma visão derivada com consistência eventual; impedir que eventos
  atrasados sobrescrevam rankings mais novos (por versão ou recálculo do estado atual).
  Testar reviews e likes simultâneos, incluindo operações repetidas, e comprovar
  contadores, médias, unicidade e ranking final corretos entre os serviços.

- [ ] **Etapa 7 — Tolerância a falhas demonstrável**
  Durante uma fila de recomendações em processamento, derrubar propositalmente um
  consumidor (por exemplo, `docker compose kill <serviço>`), mantendo outro ativo.
  Verificar redelivery de mensagens sem ack, retry, retomada dos trabalhos e ausência
  de perda de eventos ou efeitos duplicados. Repetir o teste com consumidor reiniciado;
  coletar logs do broker, publicador e workers, além da conferência do banco antes e
  depois. Documentar o que continua disponível e o que fica temporariamente atrasado.

- [ ] **Etapa 8 — Benchmark e análise de gargalos**
  Reaproveitar os scripts Locust e a medição da Entrega 1 como referência, sem
  tratar resultados de ambientes diferentes como comparação direta. Fixar dataset,
  hardware, versões, número de usuários, duração e pelo menos 5 repetições por cenário.
  Medir latência (p50/p95), throughput, falhas, tempo por job, backlog da fila e
  speedup sequencial vs. paralelo. Testar cargas crescentes e quantidades diferentes
  de workers; publicar tabelas/gráficos e explicar onde a escala deixa de ajudar.
  Registrar comandos, dados de teste e resultados em `docs/benchmark.md`.

- [ ] **Etapa 9 — Relatórios e registro do uso de IA**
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

- [ ] **Arquitetura distribuída (4/4):** todos os fluxos funcionam entre serviços
  separados; diagrama completo e justificativa de cada responsabilidade.
- [ ] **Comunicação assíncrona (4/4):** broker desacopla produtores/consumidores;
  mensagens persistem e são reprocessadas após lentidão ou reinício, sem perdas.
- [ ] **Paralelismo (4/4):** tarefa pesada fica mais rápida que a versão sequencial;
  números comprovam ganho, causa e limite de escalabilidade.
- [ ] **Benchmark (4/4):** métricas, ferramenta, dados, repetições e ambiente claros;
  resultados interpretados à luz da arquitetura, com gargalo identificado.
- [ ] **Consistência (4/4):** modelo escolhido e justificado; atualização simultânea
  ou conflito demonstrado e resolvido corretamente.
- [ ] **Tolerância a falhas (4/4):** nó/consumidor derrubado ao vivo; operação continua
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
