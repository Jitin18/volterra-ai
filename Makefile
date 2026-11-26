.PHONY: setup backend frontend test eval smoke reset

setup:            ## install backend + frontend dependencies
	cd backend && uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
	cd frontend && npm install

backend:          ## run FastAPI on :8000 (migrates + seeds on startup)
	cd backend && .venv/bin/uvicorn app.main:app --port 8000 --reload

frontend:         ## run Next.js on :3000
	cd frontend && npm run dev

test:             ## run pytest suite
	cd backend && .venv/bin/python -m pytest -q

eval:             ## run the evaluation framework and store results
	cd backend && .venv/bin/python -c "from app.services.seed import init_db; init_db(); from app.evaluation.runner import run_all; r=run_all(); print(r['run_id']); [print(f\"{x['suite']:14} {x['metric']:34} {x['value']:.3f} {'PASS' if x['passed'] else ('FAIL' if x['passed'] is False else '-')}\") for x in r['results']]"

smoke:            ## drive a full NorthStar workflow through the HTTP API (backend must be running)
	cd backend && .venv/bin/python scripts/smoke_e2e.py

reset:            ## delete local databases, uploads and generated proposals
	rm -rf backend/storage
