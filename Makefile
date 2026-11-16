DOCS ?= data/raw

.PHONY: setup models ingest serve ui test lint

setup:
	uv sync --all-extras

models:
	./scripts/pullModels.sh

ingest:
	uv run deepio ingest $(DOCS)

serve:
	uv run deepio serve

ui:
	uv run deepio ui

test:
	uv run pytest -q

lint:
	uv run ruff check src tests
