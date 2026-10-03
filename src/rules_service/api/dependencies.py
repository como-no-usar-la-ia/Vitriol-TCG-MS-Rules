"""Dependencias FastAPI para Rule Engine Service."""

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Obtener sesión de base de datos para el request."""
    from rules_service.database import get_session

    async with get_session() as session:
        yield session


DbSessionDep = Annotated[AsyncSession, Depends(get_db_session)]
