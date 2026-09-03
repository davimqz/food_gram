# food_gram

Rede social de restaurantes com recomendação personalizada — avaliação, diário de
visitas, listas, feed social e um Recommendation Engine próprio (não é "restaurante mais
bem avaliado", é "restaurante que você provavelmente vai gostar").

Projeto acadêmico de sistemas distribuídos. **Entrega 1**: arquitetura + protótipo
single-node com concorrência local (ver `ROADMAP.md`). O backend atual cobre usuários,
restaurantes, avaliações/diário, follow, likes de restaurantes, feed social e
recomendações assíncronas explicáveis.

A Entrega 1 está concluída e validada localmente com testes unitários, E2E, concorrência
e carga. Limites explícitos: é single-node, a identidade de demonstração não autentica
usuários e o worker não é um sistema distribuído tolerante a falhas.

## Onde procurar o quê

- `ROADMAP.md` — etapas da Entrega 1, o que já está feito e o que falta.
- `docs/architecture.md` — diagrama, componentes e por que cada tecnologia foi escolhida.
- `docs/concurrency.md` — onde a concorrência local aparece e como é tratada.
- `loadtest/README.md` — demonstração Locust reproduzível do lost update e da correção.
- `docs/communication.md` — REST síncrono vs. fila assíncrona, e por quê.
- `docs/risks.md` — riscos técnicos identificados, evidências e próximos passos.
- `ai-log/` — diário de uso de IA por etapa (prompts, decisões aceitas/rejeitadas,
  justificativa). Ver `ai-log/README.md` para a convenção e o contexto da disciplina.

## Rodando localmente

```bash
docker compose -f infra/docker-compose.yml up --build
```

Isso levanta Postgres (`localhost:5432`), Redis (`localhost:6379`), FastAPI
(`localhost:8000`), Next.js (`localhost:3000`) e o worker de recomendações. Antes da
primeira subida (ou depois de atualizar o código), aplique as migrações:

```bash
cd backend && .venv/bin/alembic upgrade head
```
