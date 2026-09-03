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
