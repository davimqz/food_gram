# Benchmark distribuído — Etapa 8

## Metodologia

O executor usa banco isolado `foodgram_benchmark`, dataset determinístico de 100
usuários, 200 restaurantes e 15 avaliações históricas por usuário. Cada repetição
recria os dados e preserva os mesmos pesos, rotas e semente do workload Locust.

Foram executados oito cenários, cinco vezes cada (40 rodadas válidas):

- crescimento: 10/30 s, 50/60 s e 100/90 s, sempre com 2 consumidores × 2 processos;
- topologia: 50 usuários/60 s com 1×1, 1×2, 1×4, 2×1 e 2×2.

Ambiente: Linux 7.0.0-43 x86_64, 12 CPUs lógicas, Python 3.12.3, Docker 29.1.3 e
docker-compose 1.29.2. Os valores são locais e não devem ser comparados numericamente
com medições de outro host.

Cada rodada exigiu zero falhas HTTP inesperadas, zero inconsistências de contadores ou
agregados, zero duplicatas, zero deadlocks novos, outbox e fila drenadas, DLQ vazia e
um `processed_job` por evento. Velocidade não foi usada como gate.

## Resultados agregados

Medianas das cinco repetições; a faixa entre parênteses é min–máx do p95 HTTP.

| Cenário | HTTP req/s | p50 | p95 (faixa) | Job mediano | Job p95 | Pipeline ev/s | Pico fila |
|---|---:|---:|---:|---:|---:|---:|---:|
| 10u, 2×2 | 25,52 | 9 ms | 25 ms (24–26) | 808 ms | 1.504 ms | 0,591 | 0 |
| 50u, 2×2 | 116,40 | 17 ms | 170 ms (160–190) | 2.445 ms | 2.789 ms | 0,849 | 33 |
| 100u, 2×2 | 169,72 | 110 ms | 670 ms (500–740) | 3.217 ms | 3.979 ms | 0,631 | 78 |
| 50u, 1×1 | 116,30 | 14 ms | 170 ms (98–260) | 1.895 ms | 2.543 ms | 0,542 | 38 |
| 50u, 1×2 | 105,92 | 40 ms | 320 ms (190–330) | 1.398 ms | 2.087 ms | 0,697 | 34 |
| 50u, 1×4 | 94,94 | 100 ms | 390 ms (370–440) | 1.142 ms | 1.502 ms | 0,869 | 31 |
| 50u, 2×1 | 110,00 | 23 ms | 250 ms (200–280) | 4.020 ms | 5.050 ms | 0,508 | 36 |
| 50u, 2×2 | 108,37 | 30 ms | 280 ms (150–320) | 2.743 ms | 3.458 ms | 0,721 | 34 |

![Throughput HTTP](evidence/stage8/latest/http-throughput.svg)

![p95 HTTP](evidence/stage8/latest/http-p95.svg)

![Duração dos jobs](evidence/stage8/latest/job-duration.svg)

## Análise dos gargalos

O throughput HTTP cresceu de 25,52 para 169,72 req/s entre 10 e 100 usuários, mas o p95
subiu de 25 para 670 ms e o pico de fila de 0 para 78. Em 100 usuários, adicionar carga
ainda aumenta throughput, porém com cauda e drenagem muito maiores: é o início da
saturação, não escalabilidade linear.

No grupo de topologia, com um consumidor, a duração mediana do job caiu de 1.895 ms
com 1 processo para 1.142 ms com 4 processos. Na mesma comparação, o throughput HTTP
caiu de 116,30 para 94,94 req/s e o p95 subiu de 170 para 390 ms. O pool usa CPU e
memória no mesmo host que a API, o banco e o RabbitMQ. A disputa por esses recursos
pode contribuir para a piora HTTP observada.

Dois consumidores podem receber jobs simultaneamente. O consumidor adquire o
`advisory lock` global antes de carregar o snapshot e o mantém até o fim da transação,
serializando o recálculo completo. O paralelismo ocorre entre processos dentro do job
que detém o lock. A duração registrada vai do recebimento ao commit e inclui a espera
pelo lock. Com um processo por consumidor, a mediana passou de 1.895 ms em 1×1 para
4.020 ms em 2×1. A medição inclui várias etapas do job e não isola o tempo de espera.

Entre as topologias comparadas com 50 usuários, 1×1 teve o maior throughput HTTP
(116,30 req/s) e o menor p95 mediano (170 ms). A topologia 1×4 teve o maior throughput
do pipeline assíncrono (0,869 eventos/s).

O benchmark de CPU da Etapa 5 continua válido: com dataset maior e apenas o cálculo
puro, o pool obteve até 3,375x. Não há contradição nem comparação direta; esta medição
inclui HTTP, PostgreSQL, lock, serialização, RabbitMQ e serviços disputando o mesmo host.

## Evidências e reprodução

```sh
make benchmark-distributed-smoke
make benchmark-distributed
```

O resumo JSON, CSV agregado, gráficos e arquivos brutos de cada rodada estão em
[`docs/evidence/stage8/latest`](evidence/stage8/latest). O executor recusa banco ou
projeto sem o identificador de benchmark.
