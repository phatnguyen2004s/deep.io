DOCS ?= data/raw

.PHONY: setup models ingest serve ui test lint corpus bench benchAlpha benchGold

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

corpus:
	uv run deepio bench corpus

bench:
	DEEPIO_STORE=beta uv run deepio ingest data/betaCorpus/docs --reset
	DEEPIO_STORE=beta uv run deepio bench export --out data/export/beta
	DEEPIO_STORE=beta uv run deepio bench tables --mineru data/bench/beta/mineru
	DEEPIO_STORE=beta uv run deepio bench charts
	DEEPIO_STORE=beta uv run deepio bench retrieval
	DEEPIO_STORE=beta uv run deepio bench qa

benchAlpha:
	DEEPIO_STORE=alpha uv run deepio ingest data/alphaCorpus/docs --reset
	DEEPIO_STORE=alpha uv run deepio bench export --out data/export/alpha
	DEEPIO_STORE=alpha uv run deepio bench retrieval --questions data/alphaCorpus/questionsV2.json --out data/bench/alphaFull
	DEEPIO_STORE=alpha uv run deepio bench qa --questions data/alphaCorpus/questionsV2.json --out data/bench/alphaFull

benchGold:
	DEEPIO_STORE=alpha uv run deepio bench qa --questions data/alphaCorpus/alphagold.json --out data/bench/alphaGold
