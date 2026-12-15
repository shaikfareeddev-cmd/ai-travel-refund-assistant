.PHONY: install dev test lint run demo ingest eval experiments kb-eval ocr-ablation docker clean

install:        ## install runtime dependencies
	pip install -r requirements.txt
dev:            ## install with dev tools
	pip install -e ".[dev]"
test:           ## unit + API tests with coverage
	pytest --cov=app --cov-report=term-missing
lint:
	ruff check app eval tests
run:            ## run with a real local LLM (Ollama)
	EXTRACTION_MODE=hybrid uvicorn app.main:app --reload
demo:           ## run anywhere, deterministic fake LLM
	EXTRACTION_MODE=mock uvicorn app.main:app --reload
ingest:         ## rebuild the knowledge-base index from knowledge/
	python -m app.kb.ingest
experiments:    ## full extraction + end-to-end experiment suite -> eval/results/REPORT.md
	python -m eval.experiments --trips 30 --levels 0 1 2 3 --modes rules_only hybrid ai_only
kb-eval:        ## retrieval / abstention benchmark
	python -m eval.kb_eval
ocr-ablation:
	python -m eval.ocr_ablation
docker:
	docker compose up --build
clean:
	rm -rf data eval/results .pytest_cache .coverage
