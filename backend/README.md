# backend

FastAPI + SQLAlchemy async + Alembic.

## Setup

```
python -m venv .venv
.venv/Scripts/activate   # ou source .venv/bin/activate no Linux/Mac
pip install -r requirements.txt
```

Sobe Postgres/Redis (`docker compose -f ../infra/docker-compose.yml up -d`) antes de
migrar ou rodar a API.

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
