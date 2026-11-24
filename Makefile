# Local development uses the project virtualenv. GitHub Actions installs dependencies
# in its runner Python, so it falls back to python3 when that virtualenv is absent.
PYTHON ?= $(if $(wildcard backend/.venv/bin/python),backend/.venv/bin/python,python3)
RUFF := backend/.venv/bin/ruff
MYPY := backend/.venv/bin/mypy
BANDIT := backend/.venv/bin/bandit
PIP_AUDIT := backend/.venv/bin/pip-audit
PYTEST := backend/.venv/bin/pytest
ALEMBIC := backend/.venv/bin/alembic

.PHONY: bootstrap-backend lint-backend typecheck-backend test-backend security-backend migration-check verify-backend verify-frontend verify loadtest-like-safe loadtest-like-unsafe loadtest-mvp-smoke loadtest-mvp-10 loadtest-mvp-50 loadtest-mvp-100

bootstrap-backend:
	python3 -m venv backend/.venv
	backend/.venv/bin/pip install -r backend/requirements-dev.txt

lint-backend:
	$(RUFF) check backend/app backend/unsafe_demo backend/tests backend/unit_tests backend/integration_tests loadtest
	$(RUFF) format --check backend/app backend/unsafe_demo backend/tests backend/unit_tests backend/integration_tests loadtest

typecheck-backend:
	cd backend && ../$(MYPY) app unsafe_demo

test-backend:
	cd backend && ../$(PYTEST) -q

security-backend:
	$(BANDIT) -q -r backend/app backend/unsafe_demo loadtest -ll
	$(PIP_AUDIT) --cache-dir /tmp/foodgram-pip-audit -r backend/requirements.txt
	$(PIP_AUDIT) --cache-dir /tmp/foodgram-pip-audit -r backend/requirements-dev.txt

migration-check:
	cd backend && ../$(ALEMBIC) upgrade head
	cd backend && ../$(ALEMBIC) check

verify-backend: lint-backend typecheck-backend migration-check test-backend security-backend

verify-frontend:
	docker run --rm --user "$$(id -u):$$(id -g)" -e npm_config_cache=/tmp/npm-cache -e NEXT_TELEMETRY_DISABLED=1 -v "$(CURDIR)/frontend:/app" -w /app node:22-alpine npm ci
	docker run --rm --user "$$(id -u):$$(id -g)" -e npm_config_cache=/tmp/npm-cache -e NEXT_TELEMETRY_DISABLED=1 -v "$(CURDIR)/frontend:/app" -w /app node:22-alpine npm run verify
	docker run --rm --user "$$(id -u):$$(id -g)" -e npm_config_cache=/tmp/npm-cache -v "$(CURDIR)/frontend:/app" -w /app node:22-alpine npm audit --omit=dev --audit-level=high

verify: verify-backend verify-frontend

loadtest-like-safe:
	LOADTEST_MODE=safe $(PYTHON) loadtest/run_like_demo.py

loadtest-like-unsafe:
	LOADTEST_MODE=unsafe $(PYTHON) loadtest/run_like_demo.py

loadtest-mvp-smoke:
	LOADTEST_PROFILE=smoke $(PYTHON) loadtest/run_mvp_load.py

loadtest-mvp-10:
	LOADTEST_PROFILE=10 $(PYTHON) loadtest/run_mvp_load.py

loadtest-mvp-50:
	LOADTEST_PROFILE=50 $(PYTHON) loadtest/run_mvp_load.py

loadtest-mvp-100:
	LOADTEST_PROFILE=100 $(PYTHON) loadtest/run_mvp_load.py
