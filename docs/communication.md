# Comunicação entre componentes

## Frontend ↔ Backend: REST + JSON

A maior parte das operações do sistema é CRUD sobre recursos (restaurante, avaliação,
usuário, lista) — REST é o encaixe natural, sem necessidade de GraphQL ou algo mais
elaborado nessa entrega.

```http
GET  /restaurants
GET  /restaurants/{id}
POST /reviews
POST /restaurants/{id}/like
POST /follow
GET  /users/{id}/feed
GET  /recommendations
```

## Backend ↔ Banco: SQL sobre PostgreSQL

Escolhido por transação real, integridade referencial e constraints — necessário porque o
sistema depende de garantias como "sem like duplicado" e relações íntegras. Reviews
podem ser repetidas intencionalmente, pois representam visitas diferentes.

## Backend ↔ Workers: outbox PostgreSQL + Redis Stream

O recálculo de recomendação não bloqueia a requisição HTTP e segue pela outbox/stream:

```text
POST /reviews
     │
     ├─ salva review + evento na mesma transação
     ├─ responde ao usuário
     ▼
Relay da outbox → Redis Stream
     │
     ▼
consumer group → Recommendation Engine
```

Isso evita que o usuário espere o recálculo. Se o Redis estiver indisponível durante a
publicação, o evento permanece sem `published_at` no PostgreSQL e o relay tenta novamente.
Uma falha entre `XADD` e o commit pode publicar o mesmo job outra vez;
`processed_jobs.job_id` torna essa entrega repetida inofensiva.

Essa garantia cobre a indisponibilidade durante a publicação. O Redis desta entrega não
possui persistência configurada no Compose; portanto, remover ou recriar o container pode
perder uma mensagem já publicada e ainda não processada. Essa limitação é aceita no
protótipo single-node e deve ser tratada antes de um ambiente de produção.

O feed continua montado sob demanda com uma consulta SQL única sobre as avaliações do
próprio usuário e das pessoas seguidas. Materialização assíncrona do feed é uma evolução
futura. Na Etapa 7, apenas recomendações usam o stream; o consumidor confirma a mensagem
somente depois do commit, tenta até cinco vezes e então move para o stream de dead letter.

## Síncrono vs. assíncrono

**Síncrono** (usuário espera resposta): criar avaliação, consultar restaurante, curtir,
seguir, salvar restaurante, criar lista.

**Assíncrono nesta entrega**: recalcular e persistir recomendações depois de uma review.
Taste Profile materializado, feed assíncrono e notificações permanecem evoluções futuras.
