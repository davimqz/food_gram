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
                 └─────┬────────┬─────┘
                       │        │
                  SQL  │        │ Jobs
                       │        │
             ┌─────────▼───┐  ┌─▼──────────┐
             │ PostgreSQL  │  │   Redis    │
             │             │  │   Queue    │
             └─────────────┘  └─────┬──────┘
                                    │
                              ┌─────▼──────┐
                              │  Workers   │
                              │ Feed       │
                              │ Ranking    │
                              │ Recomend.  │
                              └────────────┘
```

Tudo isso roda em uma máquina só via Docker Compose (`infra/docker-compose.yml`) — não há
nenhuma distribuição real ainda. É intencional: a Entrega 1 é sobre provar que a
arquitetura e a concorrência local funcionam antes de espalhar isso em mais de um nó.

## Por que cada peça

- **Next.js**: só precisa consumir REST e renderizar telas simples (lista, avaliação,
  feed, recomendações). Não tem nenhum requisito que justifique algo mais pesado.
- **FastAPI**: async/await nativo ajuda porque o backend faz bastante I/O (banco, fila) e
  algumas rotas fazem múltiplas consultas independentes (recomendação busca preferências,
  amigos e restaurantes ao mesmo tempo).
- **PostgreSQL**: o domínio é fundamentalmente relacional (usuário → avaliação →
  restaurante, follows, likes) e precisa de transação e constraint de verdade — não dá
  pra garantir "sem like duplicado" ou "sem review duplicada" sem isso.
- **Redis**: fila simples para o que não precisa bloquear a resposta ao usuário
  (recalcular feed, ranking, recomendação depois de uma avaliação nova).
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
