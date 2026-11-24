# backend

FastAPI + SQLAlchemy async + Alembic.

## Setup

```
python -m venv .venv
.venv/Scripts/activate   # ou source .venv/bin/activate no Linux/Mac
pip install -r requirements.txt
```

Para desenvolvimento e verificações, instale `requirements-dev.txt` no lugar de
`requirements.txt`; ele inclui as dependências de runtime e as ferramentas de teste,
lint, tipos e segurança.

Para subir o sistema completo, use o Compose principal da raiz; ele executa migrações
antes da API. Para desenvolvimento host com Redis, suba as dependências pelo Compose
legado: `docker compose -f ../infra/docker-compose.legacy.yml up -d postgres redis`.
Para consumidores RabbitMQ no host, configure `RECOMMENDATION_BROKER=rabbitmq`.
Veja `../docs/execution.md` para comandos e integração.

## Migrações

```
alembic upgrade head
```

## Rodar a API

```
uvicorn app.main:app --reload
```

## Testes

Os testes usam um banco Postgres real (`foodgram_test`, criado uma vez com
`CREATE DATABASE foodgram_test;`) — cada teste roda dentro de uma transação com rollback,
então o banco fica limpo entre execuções.

```
pytest -q
```

Da raiz do projeto, `make verify-backend` executa lint/formatação, mypy, migrações,
testes, Bandit e auditoria de dependências. Ele pressupõe Postgres local em execução e o
banco `foodgram_test` já criado.

## Processos de mensageria

Na pasta backend, com dependências instaladas:

```sh
python -m app.worker.publisher
python -m app.worker.consumer
```

Os processos selecionam o broker por `RECOMMENDATION_BROKER` (`redis` por padrão no
host, `rabbitmq` no Compose principal). `RECOMMENDATION_PROCESS_COUNT` define o
número de processos de CPU por consumidor; 1 usa o caminho sequencial e o Compose usa 2.
O comando combinado Redis anterior permanece compatível.
`python -m pytest -q unit_tests` não exige serviços externos; a suíte `tests` exige
PostgreSQL e `integration_tests` requer opt-in `TEST_RABBITMQ=1`.
