from contextlib import asynccontextmanager
from fastapi import FastAPI

from app.config import Settings
from app.errors import register_errors
from app.products.blazeaudit.router import router
from app.products.blazeaudit.service import BlazeAuditService


def create_app(settings=None, *, storage=None):
    blazeaudit = BlazeAuditService(settings or Settings(), storage=storage)

    @asynccontextmanager
    async def lifespan(_app):
        try:
            yield
        finally:
            blazeaudit.engine.dispose()

    app = FastAPI(title="Subra Platform API", lifespan=lifespan, openapi_url=None)
    app.state.blazeaudit = blazeaudit
    app.include_router(router)
    register_errors(app)

    return app
