# 02 — Modelagem de dados

## Objetivo

Etapa 2 do `ROADMAP.md`: schema do Postgres (usuários, restaurantes, avaliações, likes,
follows, listas), migração inicial via Alembic, e as constraints que já previnem
concorrência ruim de cara (`docs/concurrency.md`).

## Prompt

"Faça até a etapa 4 da entrega 01 [...]" — pedido guarda-chuva cobrindo etapas 2, 3 e 4.
Para a modelagem em si, a pergunta interna foi: dado que `docs/architecture.md` já fixa
FastAPI + async e Postgres, qual stack de ORM/migração encaixa sem overengineering para um
projeto acadêmico de uma entrega?

## Resposta / decisões

- **SQLAlchemy 2.0 (async, `Mapped`/`mapped_column`) + Alembic (`-t async`) + asyncpg**:
  consistente com a justificativa de async já registrada em `docs/architecture.md` ("async
  ajuda porque o backend faz bastante I/O"). Alternativa cogitada e rejeitada: SQL puro
  via `asyncpg` direto, sem ORM — rejeitada porque perderíamos autogenerate de migração e
  o projeto vai crescer em tabelas relacionadas (reviews→restaurantes→likes→follows) onde
  `relationship()` paga a pena.
- **`rating_avg`/`rating_count` como colunas em `restaurants`**, não calculadas via
  `AVG()` em toda leitura: decisão adiantada da Etapa 4, mas registrada aqui porque afeta
  o schema. Justificativa: `docs/concurrency.md` já pede update atômico
  (`UPDATE ... SET rating = ...`), o que só funciona se o agregado mora na própria linha
  do restaurante.
- **Sem UNIQUE(user_id, restaurant_id) em `reviews`**: rejeitada a leitura literal de
  `docs/architecture.md` ("garantias como sem review duplicada"). Interpretação aceita: a
  Etapa 4 chama isso de "diário de visitas" — revisitar e reavaliar o mesmo restaurante é
  o comportamento esperado (como Beli/Letterboxd), não um bug. "Sem review duplicada" foi
  reinterpretado como "sem duplo-submit acidental do mesmo evento", não como "uma nota por
  restaurante para sempre". Registrado como comentário no modelo `Review` para não se
  perder essa decisão depois.
- **UNIQUE(user_id, restaurant_id) em `likes`** e **UNIQUE(follower_id, followee_id) +
  CHECK(follower_id != followee_id) em `follows`**: aceitas sem alteração — exatamente o
  que `docs/concurrency.md` pede para evitar like duplicado por duplo clique e
  self-follow.
- **CHECK(rating BETWEEN 1 AND 5)** e **CHECK(price_range BETWEEN 1 AND 4)**: validação no
  banco, não só no Pydantic — decisão de defesa em profundidade (a API vai validar de
  novo, mas a constraint garante que nenhum caminho, incluindo um script de seed ou uma
  migração futura, insere dado fora do domínio).
- **Sem tabela de sessão/senha ainda**: rejeitado adicionar `password_hash` "para o
  futuro" — a Etapa 3 é explícita que não há autenticação de verdade nesta entrega,
  então uma coluna de senha não usada seria dado morto no schema.

## Teste

`backend/tests/test_schema_constraints.py` (pytest + Postgres real via
`infra/docker-compose.yml`, banco `foodgram_test`, cada teste roda em uma transação
isolada com rollback):

- like duplicado → `IntegrityError`
- follow duplicado → `IntegrityError`
- self-follow → `IntegrityError`
- review com rating fora de 1–5 → `IntegrityError`
- mesmo usuário avaliando o mesmo restaurante duas vezes → permitido (não é erro)

```
pytest tests/test_schema_constraints.py -q
5 passed
```

## Resultado

Migração `e89b05da3c01` aplicada com `alembic upgrade head` contra o Postgres local
(`docker compose -f infra/docker-compose.yml up -d`). Todas as constraints se comportam
como o documento de concorrência previa.

## Aprendizado

`docs/architecture.md` e `docs/concurrency.md` foram escritos antes de existir código, e
uma frase solta ("sem review duplicada") não sobrevive ao contato com o requisito real da
Etapa 4 ("diário de visitas"). Preferimos documentar a reinterpretação aqui a mudar os
docs de arquitetura silenciosamente.
