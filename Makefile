# Local development uses the project virtualenv. GitHub Actions installs dependencies
# in its runner Python, so it falls back to python3 when that virtualenv is absent.
PYTHON ?= $(if $(wildcard backend/.venv/bin/python),backend/.venv/bin/python,python3)
RUFF := backend/.venv/bin/ruff
MYPY := backend/.venv/bin/mypy
BANDIT := backend/.venv/bin/bandit
PIP_AUDIT := backend/.venv/bin/pip-audit
PYTEST := backend/.venv/bin/pytest
ALEMBIC := backend/.venv/bin/alembic

.PHONY: bootstrap-backend lint-backend typecheck-backend test-backend security-backend migration-check verify-backend verify-frontend verify loadtest-like-safe loadtest-like-unsafe loadtest-mvp-smoke loadtest-mvp-10 loadtest-mvp-50 loadtest-mvp-100 benchmark-recommendations-smoke benchmark-recommendations consistency-smoke consistency-demo fault-tolerance-smoke fault-tolerance-demo benchmark-distributed-smoke benchmark-distributed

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

benchmark-recommendations-smoke:
	cd backend && PARALLEL_BENCHMARK_PROFILE=smoke ../$(PYTHON) ../loadtest/run_recommendation_benchmark.py

benchmark-recommendations:
	cd backend && PARALLEL_BENCHMARK_PROFILE=full ../$(PYTHON) ../loadtest/run_recommendation_benchmark.py

consistency-smoke:
	CONSISTENCY_USERS=8 CONSISTENCY_REPETITIONS=1 $(PYTHON) loadtest/run_consistency_demo.py

consistency-demo:
	CONSISTENCY_USERS=50 CONSISTENCY_REPETITIONS=5 $(PYTHON) loadtest/run_consistency_demo.py

fault-tolerance-smoke:
	FAULT_DEMO_PROFILE=smoke FAULT_EVIDENCE_DIR=/tmp/foodgram-fault-smoke $(PYTHON) loadtest/fault_tolerance/run_demo.py

fault-tolerance-demo:
	FAULT_DEMO_PROFILE=full FAULT_EVIDENCE_DIR=docs/evidence/stage7/latest $(PYTHON) loadtest/fault_tolerance/run_demo.py

benchmark-distributed-smoke:
	DISTRIBUTED_BENCHMARK_PROFILE=smoke DISTRIBUTED_BENCHMARK_OUTPUT=/tmp/foodgram-benchmark-smoke $(PYTHON) loadtest/run_distributed_benchmark.py

benchmark-distributed:
	DISTRIBUTED_BENCHMARK_PROFILE=full DISTRIBUTED_BENCHMARK_OUTPUT=docs/evidence/stage8/latest $(PYTHON) loadtest/run_distributed_benchmark.py
