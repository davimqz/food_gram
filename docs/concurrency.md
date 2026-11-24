# Concorrência

Este documento preserva as medições locais da Entrega 1 e registra as correções que
continuam válidas. A demonstração entre API, PostgreSQL, RabbitMQ, publicador e dois
consumidores da Entrega 2 está em [consistency.md](consistency.md).

## Onde a concorrência aparece de verdade

| Situação | Problema se ignorado | Estratégia |
|---|---|---|
| Duas avaliações simultâneas no mesmo restaurante | média calculada errada | transaction + update atômico |
| Muitos likes simultâneos no mesmo restaurante | contador perdido (lost update) | `UPDATE ... SET like_count = like_count + 1` |
| Duplo clique em like | like duplicado | UNIQUE constraint (`user_id, restaurant_id`) |
| Atualização da recomendação | entrega duplicada ou worker cair antes do ACK | outbox + job idempotente + ACK manual |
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

| Versão | Esperado | Contador obtido | Linhas únicas | Falhas | p95 |
|---|---:|---:|---:|---:|---:|
| Insegura (read-modify-write) | 20 | 1 | 20 | 0 | 690 ms |
| Corrigida (update atômico + UNIQUE) | 20 | 20 | 20 | 0 | 480 ms |

O resultado inseguro confirma o lost update: a constraint preserva as 20 linhas, mas as
requisições escrevem repetidamente o mesmo valor lido. A rota de produção incrementa o
contador no banco e conserva as duas invariantes.

## Recomendação: commit antes do ACK e CPU paralela

Cada consumidor RabbitMQ aceita um job em voo. Como cada evento substitui o ranking de
todos os usuários, o job usa um advisory lock do PostgreSQL; o score de usuários é
dividido entre processos de CPU dentro dessa região. O ACK AMQP acontece somente após o
commit de recomendações e de `processed_jobs`. Se o processo cair antes do ACK, outro
consumidor recebe a mensagem e a chave idempotente evita repetir efeitos.

Reviews simultâneas atualizam `rating_sum` e `rating_count` atomicamente e derivam a
média desses inteiros, em vez de reconstruir soma a partir de uma média já arredondada.
Isso preserva a média exata sob qualquer ordem de commits.

## Testes de carga (Etapa 9)

Os perfis exercitaram criação e identificação de usuário, review, follow, like, feed e
leitura de recomendações. O executor criou dados com prefixo temporário, verificou o
PostgreSQL e o Redis depois da drenagem do worker e removeu esses dados. Médias admitem
diferença máxima de 0,01 porque `rating_avg` usa escala decimal de duas casas.

| Perfil | Janela | Requisições | Falhas/5xx | p95 geral | p95 recomendações | Inconsistências/deadlocks/jobs pendentes/DLQ |
|---:|---:|---:|---:|---:|---:|---:|
| 10 usuários | 30 s | 745 | 0 | 32 ms | 29 ms | 0 / 0 / 0 / 0 |
| 50 usuários | 3 min | 18.600 | 0 | 320 ms | 330 ms | 0 / 0 / 0 / 0 |
| 100 usuários | 5 min | 45.764 | 0 | 470 ms | 470 ms | 0 / 0 / 0 / 0 |

O perfil de 100 usuários cumpriu os critérios locais definidos: zero inconsistências ou
5xx inesperados, p95 geral abaixo de 1 s e p95 de leitura de recomendações abaixo de
500 ms. As medições são do ambiente local em 03/09/2026 e não devem ser interpretadas
como capacidade de produção distribuída.
