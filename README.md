# food_gram

Rede social acadêmica de restaurantes com avaliações, diário, follow/likes, feed e
recomendações personalizadas explicáveis. A identidade de demonstração não autentica
usuários e deve permanecer restrita ao ambiente local.

A Entrega 1 está concluída. Na Entrega 2, frontend, API, publicador e dois consumidores
usam RabbitMQ persistente; o score do Recommendation Engine é paralelizado por processos
e os modelos de consistência forte/eventual têm demonstrações reproduzíveis. As etapas
1–8 estão concluídas, incluindo `SIGKILL` real com redelivery/idempotência e benchmark
distribuído de 40 rodadas. Relatórios finais e ensaio continuam no roadmap.

## Rodar com Docker

```sh
docker compose -f infra/docker-compose.yml up --build -d --wait --wait-timeout 180
```

As migrações executam automaticamente antes da API e dos workers. Abra
`http://localhost:3000`; a API está em `http://localhost:8000/docs` e o RabbitMQ em
`http://localhost:15672` (`foodgram` / `foodgram`, credenciais locais de demonstração).
Não é necessário instalar Python ou Node no host para executar esse Compose.

## Documentação

- `ROADMAP.md`: etapas e critérios das duas entregas.
- `docs/architecture.md`: serviços, diagrama, fluxos, consistência e decisões.
- `docs/communication.md`: contrato de eventos, confirmação, ACK, retry e DLQ.
- `docs/execution.md`: testes, execução, migração de instalação Redis e limitações.
- `docs/concurrency.md`: garantias e medições históricas de concorrência.
- `docs/parallelism.md`: implementação, benchmark de CPU, speedup e perfil.
- `docs/consistency.md`: modelo, conflitos e demonstração distribuída.
- `docs/fault-tolerance.md`: kill real, redelivery, idempotência e recuperação.
- `docs/benchmark.md`: metodologia, 40 rodadas, tabelas, gráficos e gargalos.
- `docs/risks.md`: riscos técnicos e limites atuais.
- `loadtest/README.md`: carga e demonstração de concorrência da Entrega 1 com Redis.
- `ai-log/`: prompts, decisões propostas, alterações e validação observada.

## Compatibilidade

A configuração anterior está em `infra/docker-compose.legacy.yml`. O comando
`python -m app.worker.recommendations` mantém o worker combinado Redis; os novos
comandos `app.worker.publisher` e `app.worker.consumer` também suportam Redis.
Drene a fila antiga antes de trocar brokers; não existe fallback automático entre eles.
Consulte `docs/execution.md` antes de migrar uma instalação com dados existentes.
