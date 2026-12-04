.PHONY: up down test test-api test-web lint

up:
	docker compose up --build -d

down:
	docker compose down

test: test-api test-web

test-api:
	cd apps/api && python -m pytest

test-web:
	cd apps/web && npm test

lint:
	cd apps/api && python -m bandit -q -r app
	cd apps/web && npm run lint
