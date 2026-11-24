# Demonstração de likes concorrentes

O executor cria um restaurante e usuários temporários, dispara uma requisição de like por
usuário no Locust, consulta diretamente as invariantes no PostgreSQL e remove os dados ao
final. Não use o perfil inseguro fora desta demonstração acadêmica.

## Pré-requisitos

Suba o stack normal e aplique as migrações. Para a comparação insegura, habilite o perfil
com o mesmo número de usuários que será usado pelo Locust:

### Linux/macOS

```bash
UNSAFE_DEMO_EXPECTED_USERS=20 docker compose -f infra/docker-compose.yml --profile unsafe-demo up --build
```

### Windows PowerShell

```powershell
$env:UNSAFE_DEMO_EXPECTED_USERS = "20"
docker compose -f .\infra\docker-compose.yml --profile unsafe-demo up --build
```

O serviço deliberadamente inseguro fica somente em `127.0.0.1:8001`, não é importado pelo
FastAPI normal e não possui rota na documentação pública.

## Execução

Em outro terminal, com o ambiente virtual configurado:

### Linux/macOS

```bash
LOADTEST_USERS=20 make loadtest-like-safe
LOADTEST_USERS=20 make loadtest-like-unsafe
```

### Windows PowerShell

```powershell
$env:POSTGRES_PORT = "5432"
$env:LOADTEST_USERS = "20"
$env:LOADTEST_DURATION = "20s"

$env:LOADTEST_MODE = "safe"
.\backend\.venv\Scripts\python.exe .\loadtest\run_like_demo.py

$env:LOADTEST_MODE = "unsafe"
.\backend\.venv\Scripts\python.exe .\loadtest\run_like_demo.py
```

O Compose padrão publica o PostgreSQL na porta `5432`. Caso um arquivo de override local
publique essa porta como `5433`, use `$env:POSTGRES_PORT = "5433"` antes de executar os
scripts.

Cada comando falha se a versão segura não alcançar exatamente `N` linhas e contador, ou
se a versão insegura não evidenciar a perda de atualização. O JSON final contém contador,
linhas únicas, quantidade de requisições, falhas e p95. `LOADTEST_DURATION` aceita uma
duração Locust alternativa, por exemplo `5s` para smoke de CI.

## Carga dos fluxos do MVP

Com backend, Redis e worker ativos, os perfis abaixo misturam cadastro/identificação,
review, follow, like, feed e leitura de recomendações. Ao final, o executor consulta
PostgreSQL e Redis para validar contadores, médias (tolerância de 0,01 pelo scale do
campo), UNIQUE, deadlocks, outbox, mensagens entregues sem confirmação, mensagens ainda
não lidas pelo worker e dead-letter. Os dados com o prefixo temporário do teste são
removidos.

### Linux/macOS

```bash
make loadtest-mvp-smoke # 5 usuários, 10 s
make loadtest-mvp-10   # 10 usuários, 30 s
make loadtest-mvp-50   # 50 usuários, 3 min
make loadtest-mvp-100  # 100 usuários, 5 min
```

### Windows PowerShell

Para uma apresentação rápida, use o perfil `smoke`:

```powershell
$env:POSTGRES_PORT = "5432"
$env:LOADTEST_PROFILE = "smoke"
.\backend\.venv\Scripts\python.exe .\loadtest\run_mvp_load.py
```

Para executar outro perfil, substitua `smoke` por `10`, `50` ou `100`. Se o PostgreSQL
estiver publicado localmente na porta `5433`, ajuste `POSTGRES_PORT` como explicado acima.

O perfil `100` falha automaticamente se houver inconsistência/5xx, p95 geral maior ou
igual a 1 s, ou p95 de `GET /recommendations` maior ou igual a 500 ms. O CI usa apenas o
perfil `smoke` de 5 usuários por 10 s.

## Entrega 2 — fault tolerance e benchmark RabbitMQ

Os executores novos não usam o banco nem os volumes do stack principal:

```sh
make fault-tolerance-smoke
make fault-tolerance-demo
make benchmark-distributed-smoke
make benchmark-distributed
```

O fault demo mata somente o container que registrou a pausa do job sem ACK e exige
redelivery, idempotência e recuperação dos dois consumidores. O benchmark completo
recria `foodgram_benchmark` a cada rodada e executa oito cenários × cinco repetições.
Não altere os prefixos de segurança para apontar esses scripts a dados reais.

Veja [`docs/fault-tolerance.md`](../docs/fault-tolerance.md) e
[`docs/benchmark.md`](../docs/benchmark.md).
