# Execução e validação da Entrega 2

## Subida limpa com Docker

Da raiz, em uma máquina com Docker Engine e Compose v2:

```sh
docker compose -f infra/docker-compose.yml up --build -d --wait --wait-timeout 180
docker compose -f infra/docker-compose.yml ps -a
```

O serviço `migrate` deve terminar com código 0. Frontend e API têm healthchecks; os dois
consumidores e o publicador iniciam após PostgreSQL migrado e RabbitMQ saudável.
Os serviços usam a rede padrão privada do Compose. Portas de host se vinculam somente
a `127.0.0.1`: interface 3000, API 8000, PostgreSQL 5432, AMQP 5672 e gestão RabbitMQ 15672.
Credenciais locais do broker: `foodgram` / `foodgram`. Não são credenciais de produção.

O banco e RabbitMQ usam volumes. `docker compose stop` preserva os dados. Não use
`down -v` numa instalação cujos dados queira conservar.

## Gates automatizados

O workflow `.github/workflows/verify.yml` preserva os jobs backend, frontend e E2E Redis
e acrescenta `distributed`, que constrói e inicia o Compose real, executa os testes de
broker em banco separado, roda Playwright contra os containers e publica logs.

Verificações sem PostgreSQL ou RabbitMQ (após instalar `backend/requirements-dev.txt`):

```sh
cd backend
python -m pytest -q unit_tests
python -m mypy app unsafe_demo
```

Lint e formatação, a partir da raiz:

```sh
ruff check backend/app backend/unsafe_demo backend/tests backend/unit_tests backend/integration_tests loadtest
ruff format --check backend/app backend/unsafe_demo backend/tests backend/unit_tests backend/integration_tests loadtest
```

Paralelismo e consistência:

```sh
# equivalência sequencial/paralela rápida, usada pelo CI
make benchmark-recommendations-smoke

# benchmark completo: 1, 2, 4, 8, 12 e 24 processos, 5 repetições
make benchmark-recommendations

# Compose principal deve estar em execução
make consistency-smoke
make consistency-demo
```

O benchmark completo exige speedup mediano mínimo de 1,10 e falha se qualquer saída
divergir da sequencial. A demonstração de consistência falha se contador, média,
unicidade, ranking, outbox, fila ou DLQ violar as invariantes. Resultados medidos estão
em [parallelism.md](parallelism.md) e [consistency.md](consistency.md).

Tolerância a falhas e benchmark distribuído:

```sh
# kill/recovery real pré-processamento, usado no CI
make fault-tolerance-smoke

# kill nos dois pontos e evidência em docs/evidence/stage7/latest
make fault-tolerance-demo

# coleta curta, usada no CI; velocidade não é gate
make benchmark-distributed-smoke

# oito cenários × cinco repetições
make benchmark-distributed
```

Esses comandos criam projetos Compose, bancos, volumes e portas isolados e os removem ao
final. O fault demo se recusa a operar fora do prefixo `foodgram-fault-`; o benchmark
exige `foodgram-benchmark`. Resultados completos estão em
[fault-tolerance.md](fault-tolerance.md) e [benchmark.md](benchmark.md).

A suíte `backend/tests` exige banco dedicado com nome terminado em `_test` e recria
suas tabelas. Os testes de broker têm a mesma proteção e só executam com
`TEST_RABBITMQ=1`. Nunca aponte testes para o banco da aplicação.

Para integração local, crie um banco novo:

```sh
docker compose -f infra/docker-compose.yml exec -T postgres createdb -U foodgram foodgram_broker_test
```

PowerShell, na pasta `backend`, com ambiente Python de desenvolvimento ativado:

```powershell
$env:POSTGRES_DB = 'foodgram_broker_test'
$env:RABBITMQ_URL = 'amqp://foodgram:foodgram@localhost:5672/'
$env:TEST_RABBITMQ = '1'
python -m pytest -q integration_tests
```

Os testes de integração usam filas de nomes únicos e removem apenas essas filas.
Verificam backlog sem consumidor, reabertura de canal, entrega repetida sem efeito
repetido, redelivery após fechar canal sem ACK, rollback da outbox, retry e DLQ.
Eles não substituem a demonstração da Etapa 7 de matar um processo/container ao vivo.

Para Playwright contra a aplicação já iniciada, na pasta `frontend`:

```powershell
$env:PLAYWRIGHT_EXTERNAL_SERVER = '1'
$env:PLAYWRIGHT_BASE_URL = 'http://localhost:3000'
npm ci
npx playwright install chromium
npm run test:e2e
```

Sem essa variável, Playwright continua iniciando Next.js em desenvolvimento, como antes.

## Conferir consumidores e acumular fila

```sh
docker compose -f infra/docker-compose.yml exec -T rabbitmq rabbitmqctl list_queues name messages_ready messages_unacknowledged consumers
docker compose -f infra/docker-compose.yml stop worker worker-2
```

Crie uma avaliação pela interface com os consumidores parados. A API deve responder e
`messages_ready` deve aumentar. Em seguida:

```sh
docker compose -f infra/docker-compose.yml start worker worker-2
docker compose -f infra/docker-compose.yml logs --tail 100 publisher worker worker-2
```

A fila deve drenar; os logs identificam `job_id` e `processed`; a página de recomendações
lê o resultado após atualizar. Não afirmar sucesso da demonstração sem coletar as saídas.

## Instalação Redis existente e retorno ao modo legado

Não execute ambos os stacks ao mesmo tempo: compartilham portas e banco. Antes de trocar
Redis por RabbitMQ (ou o contrário), interrompa novas reviews e deixe o pipeline antigo
drenar: outbox pendente zero, mensagens pendentes/lag zero e DLQ revisada. Eventos já
marcados como publicados não são republicados automaticamente no novo broker.

O Compose legado preserva a configuração anterior:

```sh
docker compose -f infra/docker-compose.legacy.yml up --build -d
```

Como na Entrega 1, esse modo exige `alembic upgrade head` antes de usar a aplicação e
não oferece a durabilidade Redis do novo pipeline RabbitMQ. Use os comandos de
`loadtest/README.md` marcados como históricos neste modo. O benchmark RabbitMQ da
Entrega 2 usa o Compose principal em projetos isolados.

Para execução sem Compose, configure o broker pelo ambiente e rode em terminais separados:

```sh
python -m app.worker.publisher
python -m app.worker.consumer
```

`RECOMMENDATION_BROKER` aceita `redis` ou `rabbitmq`; o padrão no host é `redis` por
compatibilidade. O Compose principal seleciona `rabbitmq` explicitamente.
`RECOMMENDATION_PROCESS_COUNT` define os processos de CPU por consumidor (1 desativa
o paralelismo interno); o Compose usa 2. Ao dimensionar, multiplique esse número pela
quantidade de consumidores e compare com as CPUs disponíveis.
