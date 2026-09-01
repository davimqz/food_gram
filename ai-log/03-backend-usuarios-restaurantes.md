# 03 — Backend: usuários e restaurantes

## Objetivo

Etapa 3 do `ROADMAP.md`: FastAPI de pé, CRUD de usuário e restaurante, `GET /restaurants`
e `GET /restaurants/{id}`. Sem autenticação de verdade — só o suficiente pra ter usuário
identificável (o `user_id` viaja explícito no corpo/URL da requisição por enquanto).

## Prompt

Continuação do prompt guarda-chuva da Entrega 1. Pergunta interna: o roadmap fala em
"CRUD de usuário e restaurante", mas só lista rotas GET explicitamente — o CRUD completo
(POST/PATCH/DELETE) entra nesta etapa ou fica pra depois?

## Resposta / decisões

- **CRUD completo (POST/GET/PATCH/DELETE) para usuário e restaurante**: aceito. A palavra
  "CRUD" no roadmap não é acidental — só ter os GETs não seria CRUD. Rejeitado limitar a
  etapa só às rotas explicitamente listadas em `docs/architecture.md`, porque aquele
  documento lista as rotas *centrais* da arquitetura, não o contrato completo de toda
  rota.
- **Sem autenticação/senha**: aceito como está no roadmap. `POST /users` cria um usuário
  identificável (username/email únicos) e as rotas que precisam de um usuário recebem o
  `user_id` diretamente — simplificação explícita da Entrega 1, não descuido.
- **409 em vez de 500 para username/email duplicado**: decisão de deixar o Postgres ser a
  fonte de verdade da unicidade (constraint da Etapa 2) e traduzir o `IntegrityError` em
  `HTTPException(409)` na camada HTTP, em vez de fazer um SELECT de checagem antes do
  INSERT (que reintroduziria a janela de corrida check-then-act que `docs/concurrency.md`
  existe para evitar).
- **Validação de schema com Pydantic** (`username` alfanumérico, `price_range` 1–4,
  `EmailStr`) além da constraint do banco: rejeitada a ideia de confiar só no banco —
  queremos erro 422 com mensagem legível antes de gastar uma viagem ao Postgres para um
  erro óbvio de formato.
- **`GET /restaurants` com filtro por `cuisine` e paginação `limit`/`offset`**: aceito
  como mínimo razoável (a Etapa 6 de frontend vai precisar listar e filtrar). Rejeitada
  qualquer coisa mais elaborada (busca full-text, ordenação por distância) — fora de
  escopo da Etapa 3, entra se/quando o roadmap pedir.

## Teste

`backend/tests/test_users.py` e `backend/tests/test_restaurants.py`, via
`httpx.AsyncClient` contra a app FastAPI real (ASGI in-process) + Postgres real
(`foodgram_test`):

- criar/ler usuário e restaurante
- username duplicado → 409
- email inválido → 422
- `price_range` fora de 1–4 → 422
- 404 para usuário/restaurante inexistente
- update parcial (`PATCH`) e delete
- `GET /restaurants?cuisine=...` filtra corretamente

```
pytest -q
17 passed
```

Também validado manualmente: `uvicorn app.main:app`, `POST /restaurants` e
`GET /restaurants` batendo no Postgres local via curl.

## Resultado

API sobe, CRUD funciona fim a fim contra Postgres real. `infra/docker-compose.yml` ganhou
o serviço `backend` (com `Dockerfile` mínimo) — a partir de agora `docker compose up`
sobe API + banco + fila juntos.

## Aprendizado

Traduzir `IntegrityError` do banco em `HTTPException` em vez de checar unicidade antes do
insert é o mesmo princípio do update atômico que a Etapa 4 vai usar para a média de
avaliação: deixar o banco arbitrar a condição de corrida em vez de tentar prevenir na
aplicação.
