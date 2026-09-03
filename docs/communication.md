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
sistema depende de garantias como "sem like duplicado" e "sem review duplicada", que um
banco não-relacional não oferece de graça.

## Backend ↔ Workers: fila Redis

Operações que o usuário não precisa esperar terminar (recalcular feed, ranking,
recomendação) são publicadas numa fila em vez de rodarem na mesma requisição HTTP:

```text
POST /reviews
     │
     ├─ salva a review no Postgres
     ├─ responde ao usuário
     ▼
Redis Queue
     │
 ┌───┼────────────┐
 ▼   ▼            ▼
Feed Ranking  Recomendação
```

Isso evita que o usuário fique esperando um recálculo de ranking só para saber que a
avaliação dele foi salva.

Na Etapa 5, o feed ainda é montado sob demanda com uma consulta SQL única sobre as
avaliações do próprio usuário e das pessoas seguidas. Materialização assíncrona do feed é
uma evolução futura; a fila entra primeiro na Etapa 7 para recomendações.

## Síncrono vs. assíncrono

**Síncrono** (usuário espera resposta): criar avaliação, consultar restaurante, curtir,
seguir, salvar restaurante, criar lista.

**Assíncrono** (background, via fila): recalcular ranking, atualizar Taste Profile,
atualizar recomendações, atualizar feed, calcular similaridade entre usuários,
notificações.
