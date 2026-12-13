.PHONY: help install install-backend install-frontend migrate run-backend run-agent run-frontend test test-unit test-integration test-security test-frontend test-e2e coverage lint build deb deb-verify install-deb rpm rpm-verify install-rpm clean

PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python)

help:
	@echo "Targets: install migrate run-backend run-agent run-frontend test test-unit test-integration test-security test-frontend test-e2e coverage lint build deb deb-verify rpm rpm-verify clean"

install: install-backend install-frontend

install-backend:
	$(PYTHON) -m pip install -r backend/requirements.txt -r backend/requirements-dev.txt

install-frontend:
	cd frontend && npm ci

migrate:
	cd backend && ../.venv/bin/python -m alembic upgrade head

run-backend:
	$(PYTHON) -m uvicorn backend.app.main:app --host $${DASHER_BIND_HOST:-0.0.0.0} --port $${DASHER_BIND_PORT:-8000}

run-agent:
	$(PYTHON) -m backend.app.agent.main

run-frontend:
	cd frontend && npm run dev

test:
	$(PYTHON) -m unittest discover -s tests -v

test-unit:
	$(PYTHON) -m unittest discover -s tests/unit -t . -v

test-integration:
	$(PYTHON) -m unittest discover -s tests/integration -t . -v

test-security:
	$(PYTHON) -m unittest discover -s tests/security -t . -v

test-frontend:
	cd frontend && npm test

test-e2e:
	cd frontend && npx playwright test

coverage:
	$(PYTHON) -m coverage run --source=backend/app -m unittest discover -s tests
	$(PYTHON) -m coverage report

lint:
	$(PYTHON) -m ruff check backend tests

build:
	cd frontend && npm run build

deb:
	$(MAKE) build
	$(PYTHON) scripts/build_deb.py --out dist-deb

deb-verify:
	$(PYTHON) -m unittest tests.unit.test_packaging -v

install-deb:
	$(PYTHON) scripts/build_deb.py --install-root $(DESTDIR)

rpm:
	$(MAKE) build
	$(PYTHON) scripts/build_rpm.py --out dist-rpm

rpm-verify:
	$(PYTHON) -m unittest tests.unit.test_distro_rpm tests.unit.test_packaging -v

install-rpm:
	$(PYTHON) scripts/build_rpm.py --install-root $(DESTDIR)

clean:
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	rm -rf frontend/dist .pytest_cache dist-deb dist-rpm
