.PHONY: dev test down
dev:
	docker compose up --build
test:
	python -m pytest -q
	cd worker && go test ./...
down:
	docker compose down
