# Arquitetura

## Visão geral (Entrega 1 — single-node)

```text
                 ┌────────────────────┐
                 │      Next.js       │
                 │      Frontend      │
                 └─────────┬──────────┘
                           │
                      REST / JSON
                           │
                 ┌─────────▼──────────┐
                 │      FastAPI       │
                 │      Backend       │
                 └─────────┬──────────┘
                           │ SQL + outbox
                  ┌────────▼─────────┐
                  │   PostgreSQL     │
                  └────────┬─────────┘
                           │ lê eventos pendentes
                    ┌──────▼──────────┐
                    │ Relay do worker │
                    └──────┬──────────┘
                           │ XADD
                    ┌──────▼───────┐
                    │ Redis Stream │
                    └──────┬───────┘
                           │ consumer group
                    ┌──────▼────────────┐
                    │ Consumer do worker │
                    │ recomendações v1   │
                    └──────┬────────────┘
                           │ persiste
                           └──► PostgreSQL
```

Tudo isso roda em uma máquina só via Docker Compose (`infra/docker-compose.yml`) — não há
nenhuma distribuição real ainda. É intencional: a Entrega 1 é sobre provar que a
arquitetura e a concorrência local funcionam antes de espalhar isso em mais de um nó.

Os riscos e limitações conhecidos estão consolidados em [`risks.md`](risks.md), incluindo
a identidade de demonstração, o gargalo potencial de recomputação global e os limites
dos testes locais.

## Por que cada peça

- **Next.js**: só precisa consumir REST e renderizar telas simples (lista, avaliação,
  feed, recomendações). Não tem nenhum requisito que justifique algo mais pesado.
- **FastAPI**: async/await nativo atende o I/O do banco e mantém rotas HTTP pequenas;
  o trabalho de recomendação fica no processo worker, fora da requisição.
- **PostgreSQL**: o domínio é fundamentalmente relacional (usuário → avaliação →
  restaurante, follows, likes) e precisa de transação e constraint de verdade — não dá
  pra garantir "sem like duplicado" ou relações íntegras. Reviews repetidas são válidas
  porque representam visitas distintas.
- **Redis**: Redis Stream carrega o evento de recomendação após a outbox PostgreSQL; não
  é fonte de verdade do domínio.
- **Workers Python**: processo separado do backend pra job pesado não competir com
  requisição HTTP pelo mesmo processo/CPU.
- **Docker Compose**: única forma sensata de rodar Postgres + Redis + backend + frontend
  + worker todos juntos numa máquina de desenvolvimento sem instalar cada um manualmente.

## Módulos (lógicos, não pastas)

```text
                    APP
                     │
       ┌─────────────┼─────────────┐
       │             │             │
    SOCIAL       RESTAURANTES    PERFIL
  follow/like      search/       taste profile
  feed/comments    review/lists  history/preferences
       │             │             │
       └─────────────┼─────────────┘
                     │
             RECOMMENDATION ENGINE
                     │
          user similarity + restaurant similarity
                     │
              Recommendations
```

## Recommendation Engine (v1, determinístico)

```text
Recommendation Score =
  30% compatibilidade gastronômica
  25% avaliações de usuários semelhantes
  20% histórico do usuário
  10% localização
  10% faixa de preço
   5% popularidade
```

Todos os fatores são normalizados entre 0 e 1. Sinais pessoais indisponíveis recebem
0,5 neutro; assim cold start é ordenado principalmente pelo fator Bayesiano de
popularidade. Restaurantes já avaliados são excluídos e empates usam o menor ID para
produzir sempre a mesma ordem.

Depois de `POST /reviews`, uma outbox transacional publica `review.created` no Redis
Stream. O worker recalcula os 20 primeiros para todos os usuários e armazena score,
fatores, contribuições e explicação. `GET /recommendations` só lê esse materializado e
informa `pending` até existir uma execução, inclusive distinguindo ranking pronto vazio.

A LLM (quando entrar, não é prioridade da Entrega 1) só traduz esse score em explicação —
nunca decide o score. Isso mantém a recomendação auditável: dá pra apontar exatamente por
que um restaurante teve nota alta.

## Rotas principais (REST)

```http
GET  /restaurants
GET  /restaurants/{id}
POST /reviews
POST /restaurants/{id}/like
POST /follow
GET  /users/{id}/feed
GET  /recommendations
```
