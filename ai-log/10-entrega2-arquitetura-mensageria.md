# Entrega 2 — arquitetura e mensageria

## Uso de IA

A IA apoiou a organização da arquitetura, a integração do RabbitMQ e a revisão
dos testes. O trabalho teve como objetivo preservar os fluxos da primeira entrega
durante a mudança do pipeline de recomendações.

## Decisões e validação

O publicador e os consumidores ganharam processos separados. Foram mantidos a
outbox transacional, o ACK do consumidor após o commit e o tratamento de mensagens
repetidas. A troca entre brokers ficou explícita para permitir a drenagem da
fila durante a migração.

A validação passou por testes unitários, integração com PostgreSQL e RabbitMQ e
testes ponta a ponta contra os serviços do Compose.

[Arquitetura](../docs/architecture.md) · [Comunicação](../docs/communication.md) ·
[Validação no CI](https://github.com/davimqz/food_gram/actions/runs/45410388222)
