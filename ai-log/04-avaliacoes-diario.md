# 04 — Backend: avaliações e diário

## Objetivo

Etapa 4 do `ROADMAP.md`: `POST /reviews`, cálculo de média do restaurante com update
atômico (`UPDATE ... SET rating = ...`, não ler-calcular-escrever), e diário pessoal
(`GET /users/{id}/reviews`). Esta é a etapa central de concorrência da Entrega 1 até
agora — o resto (likes/follows) fica pra Etapa 5.

## Prompt

Continuação do prompt guarda-chuva. Pergunta interna: como expressar
"`rating_avg = (rating_avg*rating_count + novo)/(rating_count+1)`" como um único UPDATE
atômico usando SQLAlchemy Core, em vez de ler a linha, calcular em Python, e escrever de
volta (exatamente o padrão que `docs/concurrency.md` marca como errado)?

## Resposta / decisões

- **`update(Restaurant).values(rating_avg=Restaurant.rating_avg * ... )` num único
  `session.execute()`**, na mesma transação do `INSERT` da review: aceito. O SQL gerado
  referencia os valores atuais da própria linha (`rating_avg`, `rating_count`) direto no
  `SET`, então o Postgres resolve isso como uma única operação atômica sob lock de linha
  — não existe uma janela entre "ler o valor" e "escrever o novo valor" porque a
  aplicação nunca lê o valor. Alternativa rejeitada: buscar o restaurante, calcular a
  média em Python, e fazer `UPDATE restaurants SET rating_avg = :valor_calculado` — é
  exatamente o read-modify-write que `docs/concurrency.md` documenta como causa de lost
  update.
- **Teste de concorrência de verdade (`test_reviews_concurrency.py`)**: aceito criar um
  teste que dispara 20 `POST /reviews` simultâneos (`asyncio.gather`) contra o mesmo
  restaurante e verifica `rating_count == 20` e a média exata no final. Rejeitada a ideia
  de só testar sequencialmente (2 reviews, uma de cada vez) — isso prova que a fórmula
  está certa, não que ela é livre de lost update sob concorrência real. Para isso, o
  teste **não podia** usar a fixture `client` padrão (que amarra toda requisição a uma
  única sessão/transação de teste) — precisava de uma sessão por requisição, como
  aconteceria de verdade em produção. Ver comentário no topo do arquivo de teste.
- **Bug real encontrado pelo teste de concorrência**: o teardown do teste (deletar o
  restaurante criado) começou a falhar com `NotNullViolationError` em
  `reviews.restaurant_id`. Causa: o FK tem `ON DELETE CASCADE` no banco (Etapa 2), mas
  sem `passive_deletes=True` na `relationship()` do SQLAlchemy, o ORM tenta colocar
  `NULL` nas linhas filhas antes de deletar o pai — e a coluna é `NOT NULL`. Corrigido
  adicionando `passive_deletes=True` em `Restaurant.reviews` e `User.reviews`
  (`app/models.py`), deixando o Postgres cuidar do cascade de verdade. Registrado como
  aprendizado abaixo — não é um caso hipotético, ia quebrar a primeira vez que alguém
  tentasse apagar um restaurante com avaliação.
- **`ORDER BY created_at DESC` sem desempate**: o primeiro teste do diário falhou de
  forma não-determinística porque duas reviews criadas em sequência rápida podem cair no
  mesmo timestamp. Corrigido para `ORDER BY created_at DESC, id DESC` — decisão de
  desempate por ordem de inserção, que é o comportamento esperado de um diário.

## Teste

`backend/tests/test_reviews.py` (fluxo normal) + `backend/tests/test_reviews_concurrency.py`
(concorrência real):

- criar review atualiza `rating_avg`/`rating_count` corretamente (sequencial, 2 reviews)
- review para usuário/restaurante inexistente → 404
- rating fora de 1–5 → 422
- diário lista as reviews do usuário, mais recente primeiro
- diário de usuário inexistente → 404
- deletar restaurante com reviews existentes cascade sem erro (regressão do bug acima)
- **20 `POST /reviews` concorrentes no mesmo restaurante → `rating_count == 20` e média
  exata, sem lost update**

```
pytest -q
28 passed
```

(25 antes da revisão de código; +3 testes de regressão adicionados pelos achados do
`code-review`, ver seção abaixo.)

## Revisão de segurança e boas práticas (skills `security-review` + `code-review`)

Antes de fechar as etapas 2–4, rodadas as duas skills sobre todo o backend novo
(`app/`, `alembic/`, `docker-compose.yml`, `Dockerfile`):

- **`security-review`**: nenhum achado com confiança ≥ 8. Checou injeção SQL (tudo via
  SQLAlchemy parametrizado, incluindo o UPDATE atômico), mass assignment nos PATCH
  (schemas Pydantic com campo fixo), deserialização insegura, path traversal, segredos
  hardcoded. Ausência de autenticação foi propositalmente excluída da varredura — é
  simplificação documentada da entrega, não uma falha.
- **`code-review`**: 7 achados. Aceitos e corrigidos:
  - `POST /reviews` sem tratamento de `IntegrityError` no commit — corrida com um
    `DELETE` concorrente de usuário/restaurante virava 500 em vez de 404. Corrigido com
    `try/except IntegrityError` (mesmo padrão de `create_user`).
  - `test_user_can_review_same_restaurant_more_than_once` só checava que o restaurante
    existia, não que as duas reviews foram persistidas — corrigido para consultar as
    reviews de verdade.
  - `username`/`email` com unicidade case-sensitive: `"Davi"` e `"davi"` passavam como
    contas diferentes. Corrigido com normalização para minúsculas via `field_validator`
    no `UserCreate` — sem isso a mensagem de erro 409 ("já em uso") seria enganosa.
  - `UserUpdate`/`RestaurantUpdate` sem `extra="forbid"`: um `PATCH` com campo
    desconhecido (ex.: `{"rating_avg": 5.0}`) era silenciosamente ignorado e retornava
    200 sem alterar nada. Corrigido para 422 — `rating_avg`/`rating_count` só mudam via
    `POST /reviews` (update atômico), nunca por edição direta.
  - Rejeitados (fora de escopo/errados nesta etapa):
    - Extrair o UPDATE atômico para um helper reutilizável — abstração prematura para um
      único uso; a etapa 5 (likes) vai decidir se vale a pena quando o segundo caso
      existir de verdade.
    - Generalizar `passive_deletes=True` para relações que ainda não existem
      (likes/follows/lists são Etapa 5) — nada para corrigir ainda, fica registrado aqui
      como lembrete para quando essas `relationship()` forem escritas.
  - **Uma sugestão foi testada e revertida**: paralelizar as duas checagens de
    existência (`session.get(User, ...)` e `session.get(Restaurant, ...)`) com
    `asyncio.gather`. Parecia alinhado com `docs/concurrency.md`
    ("paralelizar o que é independente"), mas as duas chamadas usam a mesma
    `AsyncSession` — `asyncio.gather` nelas trava o pool de conexões
    (`sqlalchemy.exc.TimeoutError`, confirmado rodando a suite). `asyncio.gather` só
    vale para sessões/conexões independentes, não para duas operações na mesma sessão.
    Revertido para awaits sequenciais, com comentário no código explicando por quê.

## Resultado

`POST /reviews` e `GET /users/{id}/reviews` funcionando; a média do restaurante nunca
perde atualização mesmo sob 20 requisições simultâneas na mesma linha.

## Aprendizado

O teste de concorrência não serviu só para confirmar a fórmula do update atômico — ele
expôs um bug de verdade (cascade delete quebrado) que os testes sequenciais não
alcançavam, porque só apareceu no teardown de um cenário com múltiplas reviews reais no
banco. Reforça a razão de `docs/concurrency.md` insistir em testar concorrência real
(Etapa 8/9) e não só a lógica isolada.
