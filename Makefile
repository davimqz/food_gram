PYTHON := backend/.venv/bin/python
RUFF := backend/.venv/bin/ruff
MYPY := backend/.venv/bin/mypy
BANDIT := backend/.venv/bin/bandit
PIP_AUDIT := backend/.venv/bin/pip-audit
PYTEST := backend/.venv/bin/pytest
ALEMBIC := backend/.venv/bin/alembic

.PHONY: bootstrap-backend lint-backend typecheck-backend test-backend security-backend migration-check verify-backend

bootstrap-backend:
	python3 -m venv backend/.venv
	backend/.venv/bin/pip install -r backend/requirements-dev.txt

lint-backend:
	$(RUFF) check backend/app backend/tests
	$(RUFF) format --check backend/app backend/tests

typecheck-backend:
	cd backend && ../$(MYPY) app

test-backend:
	cd backend && ../$(PYTEST) -q

security-backend:
	$(BANDIT) -q -r backend/app -ll
	$(PIP_AUDIT) --cache-dir /tmp/foodgram-pip-audit -r backend/requirements.txt

migration-check:
	cd backend && ../$(ALEMBIC) upgrade head
	cd backend && ../$(ALEMBIC) check

verify-backend: lint-backend typecheck-backend migration-check test-backend security-backend
