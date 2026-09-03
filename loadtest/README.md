# Demonstração de likes concorrentes

O executor cria um restaurante e usuários temporários, dispara uma requisição de like por
usuário no Locust, consulta diretamente as invariantes no PostgreSQL e remove os dados ao
final. Não use o perfil inseguro fora desta demonstração acadêmica.

## Pré-requisitos

Suba o stack normal e aplique as migrações. Para a comparação insegura, habilite o perfil
com o mesmo número de usuários que será usado pelo Locust:

```bash
UNSAFE_DEMO_EXPECTED_USERS=20 docker compose -f infra/docker-compose.yml --profile unsafe-demo up --build
```

O serviço deliberadamente inseguro fica somente em `127.0.0.1:8001`, não é importado pelo
FastAPI normal e não possui rota na documentação pública.

## Execução

Em outro terminal, com o ambiente virtual configurado:

```bash
LOADTEST_USERS=20 make loadtest-like-safe
LOADTEST_USERS=20 make loadtest-like-unsafe
```

Cada comando falha se a versão segura não alcançar exatamente `N` linhas e contador, ou
se a versão insegura não evidenciar a perda de atualização. O JSON final contém contador,
linhas únicas, falhas, throughput, p50, p95 e p99. `LOADTEST_DURATION` aceita uma duração
Locust alternativa, por exemplo `5s` para smoke de CI.

## Carga dos fluxos do MVP

Com backend, Redis e worker ativos, os perfis abaixo misturam cadastro/identificação,
review, follow, like, feed e leitura de recomendações. Ao final, o executor consulta
PostgreSQL e Redis para validar contadores, médias (tolerância de 0,01 pelo scale do
campo), UNIQUE, deadlocks, outbox, mensagens pendentes e dead-letter. Os dados com o
prefixo temporário do teste são removidos.

```bash
make loadtest-mvp-10   # 10 usuários, 30 s
make loadtest-mvp-50   # 50 usuários, 3 min
make loadtest-mvp-100  # 100 usuários, 5 min
```

O perfil `100` falha automaticamente se houver inconsistência/5xx, p95 geral maior ou
igual a 1 s, ou p95 de `GET /recommendations` maior ou igual a 500 ms. O CI usa apenas o
perfil `smoke` de 5 usuários por 10 s.
