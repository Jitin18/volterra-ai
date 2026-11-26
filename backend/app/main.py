"""Volterra AI — FastAPI application."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import catalog, evaluation, insights, quotes, rfps, workflows
from app.config import get_settings
from app.graph.runner import get_runner
from app.services.seed import init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("volterra")


@asynccontextmanager
async def lifespan(_: FastAPI):
    counts = init_db()
    get_runner()
    log.info("Database ready %s; LLM mode: %s", counts, get_settings().effective_llm_mode)
    yield


app = FastAPI(
    title="Volterra AI API",
    version="1.0.0",
    description=(
        "Agentic RFP-to-Proposal automation for EV charging infrastructure (portfolio proof-of-concept). "
        "All products, prices, customers and compliance rules are synthetic demonstration data."
    ),
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for r in (catalog.router, rfps.router, workflows.router, quotes.router, insights.router, evaluation.router):
    app.include_router(r)


@app.get("/health", tags=["system"])
def health() -> dict:
    return {"status": "ok"}


@app.exception_handler(Exception)
async def unhandled(_: Request, exc: Exception):  # pragma: no cover - last resort
    log.exception("Unhandled error")
    return JSONResponse(status_code=500, content={"detail": f"Internal error: {type(exc).__name__}"})
