# Concorrência

Escopo da Entrega 1: concorrência **local**, num nó só — múltiplas requisições
simultâneas contra o mesmo backend/banco. Concorrência entre nós distribuídos é assunto
de entrega futura.

## Onde a concorrência aparece de verdade

| Situação | Problema se ignorado | Estratégia |
|---|---|---|
| Duas avaliações simultâneas no mesmo restaurante | média calculada errada | transaction + update atômico |
| Muitos likes simultâneos no mesmo restaurante | contador perdido (lost update) | `UPDATE ... SET like_count = like_count + 1` |
| Duplo clique em like | like duplicado | UNIQUE constraint (`user_id, restaurant_id`) |
| Atualização da recomendação | entrega duplicada ou worker cair antes do ACK | outbox + job idempotente + `XAUTOCLAIM` |
| Rankings globais recalculados juntos | deletes/inserts concorrentes | advisory lock transacional |
| Vários pedidos de recomendação ao mesmo tempo | fila/worker sobrecarregado | worker pool com concorrência limitada |
| Mesmo job de recomendação disparado duas vezes | processamento duplicado | idempotency key por job |

## Caso central da demonstração: likes concorrentes

```text
likes = 100

Thread A lê 100        Thread B lê 100
Thread A escreve 101   Thread B escreve 101

Resultado: 101 (errado — deveriam ser 102)
```

Likes nesta entrega pertencem a restaurantes, conforme o schema e o `ROADMAP.md`.
Corrigido com insert idempotente e update atômico direto no banco, sem passar pelo ciclo
ler → somar → escrever na aplicação:

```sql
UPDATE restaurants
SET like_count = like_count + 1
WHERE id = :restaurant_id;
```

Plano de demonstração (Etapa 8 do roadmap): disparar N requisições simultâneas de like
contra o mesmo restaurante com Locust, uma vez na versão insegura e outra na corrigida, e
comparar o contador final esperado vs. obtido.

Medição executada localmente em 03/09/2026 com 20 usuários distintos, uma requisição por
usuário, PostgreSQL e FastAPI em containers locais. O executor validou também a contagem
das linhas `likes` no banco e removeu os dados efêmeros ao terminar.

| Versão | Esperado | Contador obtido | Linhas únicas | Falhas | Throughput | p50 / p95 / p99 |
|---|---:|---:|---:|---:|---:|---:|
| Insegura (read-modify-write) | 20 | 1 | 20 | 0 | 28,59 req/s | 680 / 690 / 690 ms |
| Corrigida (update atômico + UNIQUE) | 20 | 20 | 20 | 0 | 40,95 req/s | 470 / 480 / 480 ms |

O resultado inseguro confirma o lost update: a constraint preserva as 20 linhas, mas as
requisições escrevem repetidamente o mesmo valor lido. A rota de produção incrementa o
contador no banco e conserva as duas invariantes.

## Recomendação: concorrência limitada e commit antes do ACK

O consumidor aceita quatro jobs em voo por padrão. Como cada evento substitui o ranking
de todos os usuários, a região de recomputação é serializada por um advisory lock do
PostgreSQL; relay e leitura do stream continuam concorrentes. O `XACK` acontece somente
após o commit de recomendações e de `processed_jobs`. Se o processo cair antes do ACK,
outro consumidor recupera a mensagem após 60 segundos e o job idempotente evita repetir
efeitos.

## Metas de teste de carga (Etapa 9)

```text
0 inconsistências
0 race conditions
0 deadlocks
0 duplicações indevidas (like/review duplicado)
```

Resultados reais de execução do Locust entram aqui depois que a Etapa 9 rodar — este
documento não deve ficar com números inventados.
