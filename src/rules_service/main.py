"""CLI y FastAPI app para Rule Engine Service."""

import click
import uvicorn
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from rules_service.config import get_settings

settings = get_settings()


@click.group()
@click.version_option(version="0.1.0")
def cli():
    """Rule Engine Service - Gestión de reglas de formatos y bans."""
    pass


@cli.command()
@click.option("--host", default="0.0.0.0", help="Host to bind to")
@click.option("--port", default=8007, type=int, help="Port to bind to")
@click.option("--reload", is_flag=True, help="Enable auto-reload")
def serve(host: str, port: int, reload: bool):
    """Iniciar servidor HTTP."""
    uvicorn.run(
        "rules_service.main:app",
        host=host,
        port=port,
        reload=reload,
    )


@cli.command(name="seed-data")
def seed_data():
    """Insertar datos iniciales (juegos + formatos MTG) de forma idempotente."""
    import asyncio

    from rules_service.database import init_db
    from rules_service.services.seed_service import seed_initial_data

    init_db()
    stats = asyncio.run(seed_initial_data())

    click.echo("")
    click.echo("✅ Seed completado:")
    click.echo(f"   Juegos creados:      {stats['games_created']}")
    click.echo(f"   Formatos creados:    {stats['formats_created']}")
    click.echo(f"   Constraints creados: {stats['constraints_created']}")


@cli.command()
def health():
    """Verificar salud del servicio."""
    import httpx

    url = f"http://localhost:{settings.api_port}/health"
    try:
        response = httpx.get(url, timeout=settings.http_timeout)
        click.echo(response.json())
    except Exception as e:
        click.echo(f"Health check falló: {e}", err=True)
        raise click.Abort()


@asynccontextmanager
async def lifespan(app):
    """Gestionar ciclo de vida de la aplicación."""
    from rules_service.database import init_db, close_db

    init_db()
    yield
    await close_db()


def create_app():
    """Crear aplicación FastAPI."""
    from fastapi import FastAPI
    from rules_service.api.routes import router, health_router

    app = FastAPI(
        title="Rule Engine Service",
        description="Gestión de reglas de formatos, bans y validación de mazos",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.include_router(health_router)
    app.include_router(router)

    @app.get("/")
    async def root():
        """Endpoint raíz."""
        return {
            "service": "rules-service",
            "version": "0.1.0",
            "status": "running",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    return app


app = create_app()


if __name__ == "__main__":
    cli()
