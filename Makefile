.PHONY: init up down logs migrate test lint format check frontend-build backend-shell db-shell

init:
	./scripts/bootstrap.sh

up: init
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f --tail=200

migrate:
	docker compose run --rm migrate

test:
	docker compose run --rm api pytest -q

lint:
	docker compose run --rm api ruff check --select E9,F app alembic tests

format:
	docker compose run --rm api ruff format app alembic tests

check:
	./scripts/check.sh

frontend-build:
	docker compose build web

backend-shell:
	docker compose exec api sh

db-shell:
	docker compose exec db psql -U $${POSTGRES_USER:-lottery} -d $${POSTGRES_DB:-lottery_quant}
