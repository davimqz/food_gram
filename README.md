# food_gram

Rede social acadêmica de restaurantes com avaliações, diário, follow/likes, feed e
recomendações personalizadas explicáveis. A identidade de demonstração não autentica
usuários e deve permanecer restrita ao ambiente local.

A Entrega 1 está documentada como concluída. A implementação inicial da Entrega 2 separa
publicador e dois consumidores e utiliza RabbitMQ persistente. A execução distribuída
completa deve ser validada pelo job `distributed` do CI ou numa máquina com Docker;
paralelismo de CPU, benchmarks e demonstração de falha ao vivo continuam pendentes.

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
- `docs/concurrency.md`: garantias e medições históricas da Entrega 1.
- `docs/risks.md`: riscos técnicos e limites atuais.
- `loadtest/README.md`: carga e demonstração de concorrência da Entrega 1 com Redis.
- `ai-log/`: prompts, decisões propostas, alterações e validação observada.

## Compatibilidade

A configuração anterior está em `infra/docker-compose.legacy.yml`. O comando
`python -m app.worker.recommendations` mantém o worker combinado Redis; os novos
comandos `app.worker.publisher` e `app.worker.consumer` também suportam Redis.
Drene a fila antiga antes de trocar brokers; não existe fallback automático entre eles.
Consulte `docs/execution.md` antes de migrar uma instalação com dados existentes.
