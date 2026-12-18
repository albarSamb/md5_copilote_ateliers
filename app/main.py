"""Entry point: the API is a sub-application under /api, the front-end is served at /."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles

from app.graph.neo4j_client import close_driver
from app.routers import (
    alertes,
    ask,
    auth,
    compta,
    dashboard,
    devis,
    devis_anciens,
    factures,
    health,
    pre_devis,
    referentiel,
    transcription,
)
from app.routers.auth import require_session

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

# Separate sub-application so that unknown /api paths and wrong methods get JSON
# API errors (404/405) instead of falling through to the static front-end.
# No public API documentation: it would list every route (#37).
api = FastAPI(title="Copilote de l'atelier de Bruno", version="0.1.0", docs_url=None, redoc_url=None, openapi_url=None)
# Public: health, keep-alive (own token) and login.
api.include_router(health.router)
api.include_router(auth.router)
# Everything else needs Bruno's session.
PROTECTED_ROUTERS = (
    referentiel, ask, devis, dashboard, compta, alertes, factures, devis_anciens, pre_devis, transcription,
)
for module in PROTECTED_ROUTERS:
    api.include_router(module.router, dependencies=[Depends(require_session)])


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    close_driver()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/api", api)
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
