.PHONY: help install install-backend install-frontend migrate run-backend run-agent run-frontend test test-unit test-integration test-security lint build clean

PYTHON ?= python

help:
	@echo "Targets: install migrate run-backend run-agent run-frontend test test-unit test-integration test-security lint build clean"

install: install-backend install-frontend

install-backend:
	$(PYTHON) -m pip install -r backend/requirements.txt -r backend/requirements-dev.txt

install-frontend:
	cd frontend && npm ci

migrate:
	cd backend && alembic upgrade head

run-backend:
	$(PYTHON) -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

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

lint:
	$(PYTHON) -m ruff check backend tests

build:
	cd frontend && npm run build

clean:
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	rm -rf frontend/dist .pytest_cache
