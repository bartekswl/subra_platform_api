import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings
from app.errors import ApiError, register_errors
from app.products.blazeaudit.backups import cleanup_expired
from app.products.blazeaudit.router import router
from app.products.blazeaudit.service import BlazeAuditService

logger = logging.getLogger(__name__)


async def cleanup_backups(service, stop):
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=300)
        except TimeoutError:
            try:
                await asyncio.to_thread(cleanup_expired, service.engine, service.storage)
            except (ApiError, SQLAlchemyError):
                logger.warning("BlazeAudit backup cleanup will retry.")


def create_app(settings=None, *, storage=None):
    blazeaudit = BlazeAuditService(settings or Settings(), storage=storage)

    @asynccontextmanager
    async def lifespan(_app):
        stop = asyncio.Event()
        cleanup = asyncio.create_task(cleanup_backups(blazeaudit, stop))
        try:
            yield
        finally:
            stop.set()
            await cleanup
            blazeaudit.engine.dispose()

    app = FastAPI(title="Subra Platform API", lifespan=lifespan, openapi_url=None)
    app.state.blazeaudit = blazeaudit
    app.include_router(router)
    register_errors(app)

    return app
