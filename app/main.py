"""Entry point: the API is a sub-application under /api, the front-end is served at /."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.graph.neo4j_client import close_driver
from app.routers import alertes, ask, compta, dashboard, devis, devis_anciens, factures, health, pre_devis, referentiel

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

# Separate sub-application so that unknown /api paths and wrong methods get JSON
# API errors (404/405) instead of falling through to the static front-end.
api = FastAPI(title="Copilote Ateliers Michel", version="0.1.0")
api.include_router(health.router)
api.include_router(referentiel.router)
api.include_router(ask.router)
api.include_router(devis.router)
api.include_router(dashboard.router)
api.include_router(compta.router)
api.include_router(alertes.router)
api.include_router(factures.router)
api.include_router(devis_anciens.router)
api.include_router(pre_devis.router)


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    close_driver()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/api", api)
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
