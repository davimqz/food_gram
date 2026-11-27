# food_gram

Rede social acadêmica de restaurantes com avaliações, diário, follow/likes, feed e
recomendações personalizadas explicáveis. A identidade de demonstração não autentica
usuários e deve permanecer restrita ao ambiente local.

A Entrega 1 cobre o protótipo single-node e a concorrência local. A Entrega 2 separa
os serviços, distribui jobs de recomendação por mensageria e mede desempenho,
consistência e recuperação. O [roadmap](ROADMAP.md) acompanha as duas entregas.

## Rodar com Docker

Na raiz do repositório, com o Docker em execução e o Compose v2 disponível:

```sh
docker compose -f infra/docker-compose.yml up --build -d --wait --wait-timeout 180
docker compose -f infra/docker-compose.yml ps -a
```

O serviço `migrate` deve sair com código 0. A API e os workers iniciam após a
migração. Com as portas padrão, abra
`http://localhost:3000`; a API está em `http://localhost:8000/docs` e o RabbitMQ em
`http://localhost:15672` (`foodgram` / `foodgram`, credenciais locais de demonstração).
Não é necessário instalar Python ou Node no host para executar esse Compose.

## Relatório técnico da Entrega 2

### Arquitetura e mensageria

```mermaid
flowchart LR
    Browser[Navegador] --> Web[Next.js]
    Web -->|HTTP e JSON| API[FastAPI]
    API -->|dados da aplicação e outbox| DB[(PostgreSQL)]
    Migration[Migração Alembic] --> DB
    DB -->|eventos pendentes| Publisher[Publicador]
    Publisher -->|publicação confirmada| Broker[(RabbitMQ)]
    Broker -->|entrega| W1[Consumidor 1]
    Broker -->|entrega| W2[Consumidor 2]
    W1 -->|ranking e job processado| DB
    W2 -->|ranking e job processado| DB
    W1 -->|ACK após commit| Broker
    W2 -->|ACK após commit| Broker
```

O Next.js cuida da interface, a API aplica as regras de negócio e o PostgreSQL
mantém os dados transacionais. O Alembic prepara o schema antes da aplicação.
Avaliação e evento são gravados juntos na outbox. O publicador em processo
separado envia o evento em segundo plano, e o RabbitMQ mantém filas e mensagens
persistentes para que os consumidores possam trabalhar no próprio ritmo. Dois
consumidores permitem que outro assuma uma mensagem sem ACK. A entrega é ao menos
uma vez. O identificador único do job evita efeitos duplicados e as tentativas
esgotadas vão para uma fila de mensagens com falha.
[Arquitetura detalhada](docs/architecture.md) · [Contrato de mensageria](docs/communication.md)

### Paralelismo e desempenho

O [motor de recomendações](backend/app/recommendations/engine.py) divide o cálculo
do score por grupos de usuários em um pool de processos. O consumidor mantém a
transação e o `advisory lock` desde a leitura do snapshot até o commit, permitindo
um recálculo completo por vez. No teste isolado, com 240 usuários, 600 restaurantes
e 40 avaliações por usuário, a mediana caiu de **9,515 s para 2,819 s** entre 1 e
24 processos (**3,375×**), com saída equivalente e ganho marginal após 12 processos.
[Metodologia e resultados do cálculo](docs/parallelism.md)

O benchmark do sistema usou Locust em Docker sobre Linux, com 12 CPUs lógicas,
100 usuários cadastrados, 200 restaurantes e 15 avaliações históricas por usuário.
Foram **40 rodadas válidas**, com cinco repetições de cada um dos oito cenários.
A tabela resume duas das topologias testadas sob carga de 50 usuários.

| Consumidores × processos por consumidor | HTTP req/s | Latência p95 | Eventos/s |
| --- | ---: | ---: | ---: |
| 1 × 1 | 116,30 | 170 ms | 0,542 |
| 1 × 4 | 94,94 | 390 ms | 0,869 |

Mais processos aumentaram a vazão de eventos nessa comparação, enquanto a latência
HTTP subiu na mesma máquina. O lock global limita quantos rankings podem ser
recalculados simultaneamente, e a disputa por CPU entre os serviços ajuda a explicar
o custo observado no HTTP.
[Metodologia, tabelas e gráficos](docs/benchmark.md)

### Consistência e recuperação

Avaliações, agregados, curtidas, follows e outbox têm consistência forte no
PostgreSQL, com transações, restrições e updates atômicos. O ranking tem
consistência eventual para que a API conclua a avaliação antes do recálculo.
Em cinco rodadas com 50 usuários concorrentes, o contador registrou 50 curtidas,
a média ficou em 2,98 e o ranking final coincidiu com a referência sequencial.
[Teste de consistência](docs/consistency.md)

O teste derrubou um consumidor com `SIGKILL` em dois pontos: antes do processamento
e após o commit, antes do ACK. Nos dois casos o RabbitMQ reentregou a mensagem ao
outro consumidor, a API continuou respondendo e o evento deixou um único job
registrado, com ranking correto e fila de falhas vazia.
[Procedimento e resultado](docs/fault-tolerance.md) · [Logs e evidências](docs/evidence/stage7/latest)

## Verificação e demonstrações

| O que verificar | Onde encontrar os passos |
| --- | --- |
| Serviços, consumidores do RabbitMQ e testes ponta a ponta | [Guia de execução](docs/execution.md) |
| Equivalência e desempenho do cálculo sequencial e paralelo | [Paralelismo](docs/parallelism.md) |
| Atualizações simultâneas e ranking final | [Consistência](docs/consistency.md) |
| Queda de um consumidor, reentrega e recuperação | [Tolerância a falhas](docs/fault-tolerance.md) |
| Comparação de cargas e configurações em 40 rodadas | [Benchmark distribuído](docs/benchmark.md) |

## Documentação complementar

- [Comunicação](docs/communication.md) — contrato de eventos, ACK, retry e DLQ.
- [Concorrência](docs/concurrency.md) — garantias e medições locais.
- [Riscos](docs/risks.md) — limites técnicos e operacionais.
- [Testes de carga da Entrega 1](loadtest/README.md) — demonstração de concorrência com Redis.
- [Diário de IA](ai-log/README.md) — uso por etapa, decisões e validação.

## Compatibilidade

A configuração anterior está em `infra/docker-compose.legacy.yml`. O comando
`python -m app.worker.recommendations` mantém o worker combinado Redis; os novos
comandos `app.worker.publisher` e `app.worker.consumer` também suportam Redis.
Drene a fila antiga antes de trocar brokers; não existe fallback automático entre eles.
Consulte `docs/execution.md` antes de migrar uma instalação com dados existentes.
