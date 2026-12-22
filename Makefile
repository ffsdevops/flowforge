.PHONY: dev test down status logs check-compose monitoring

dev:
	docker compose up --build

test:
	python -m pytest -q
	cd worker && go test -race ./... && go vet ./...
	cd studio && npm test

status:
	docker compose ps -a

logs:
	docker compose logs --tail 50 api worker broker db

check-compose:
	docker compose -f compose.yaml -f compose.monitoring.yaml config --quiet

monitoring:
	docker compose -f compose.yaml -f compose.monitoring.yaml up -d

down:
	docker compose -f compose.yaml -f compose.monitoring.yaml down
