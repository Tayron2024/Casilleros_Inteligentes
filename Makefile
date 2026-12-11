.PHONY: up down logs test shell sim build ps restart grafana gateway

up:
	docker compose up --build -d

build:
	docker compose build

down:
	docker compose down

logs:
	docker compose logs -f

ps:
	docker compose ps

restart:
	docker compose restart

test:
	docker compose run --rm web pytest

shell:
	docker compose exec web python manage.py shell

sim:
	docker compose --profile sim up

grafana:
	docker compose up -d prometheus grafana

gateway:
	docker compose logs -f device_gateway
