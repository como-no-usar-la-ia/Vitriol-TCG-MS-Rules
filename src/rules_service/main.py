"""CLI y FastAPI app para Rule Engine Service."""

import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import click
import uvicorn

from rules_service.config import get_settings

logger = logging.getLogger(__name__)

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
    """Insertar datos iniciales (juegos + formatos MTG + Lairen) de forma idempotente."""
    import asyncio

    from rules_service.database import init_db
    from rules_service.services.seed_service import seed_initial_data

    init_db()
    stats = asyncio.run(seed_initial_data())

    click.echo("")
    click.echo("✅ Seed completado:")
    click.echo(f"   Juegos creados:      {stats['games_created']}")
    click.echo(f"   Game formats creados: {stats['game_formats_created']}")
    click.echo(f"   Rule formats creados: {stats['rule_formats_created']}")
    click.echo(f"   Constraints creados: {stats['constraints_created']}")


@cli.command(name="seed-lairen-bans")
def seed_lairen_bans_cmd():
    """Insertar bans de Lairen desde catalog_item.attributes.prohibited."""
    import asyncio

    from rules_service.database import init_db
    from rules_service.services.seed_service import seed_lairen_bans

    init_db()
    stats = asyncio.run(seed_lairen_bans())

    click.echo("")
    click.echo("✅ Seed bans Lairen completado:")
    click.echo(f"   Formatos procesados: {stats['formats_processed']}")
    click.echo(f"   Bans insertados:     {stats['bans_added']}")
    click.echo(f"   Bans omitidos:       {stats['bans_skipped']}")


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
        raise click.Abort() from None


@cli.command(name="sync-bans")
@click.option("--game", default="mtg", help="Game code to sync (default: mtg)")
def sync_bans(game: str):
    """Sincronizar bans desde Scryfall API."""
    import asyncio

    from rules_service.database import get_session, init_db
    from rules_service.services.sync_service import ScryfallBanSync

    init_db()

    async def do_sync():
        async with get_session() as session:
            sync = ScryfallBanSync(session)
            return await sync.sync_bans(game)

    stats = asyncio.run(do_sync())

    if "error" in stats:
        click.echo(f"❌ Error: {stats['error']}", err=True)
        raise click.Abort()

    click.echo("")
    click.echo(f"✅ Sync completado para {game}:")

    total_added = 0
    total_removed = 0
    total_unchanged = 0
    total_errors = 0

    for format_code, format_stats in stats.items():
        if format_stats.get("skipped"):
            continue
        total_added += format_stats.get("added", 0)
        total_removed += format_stats.get("removed", 0)
        total_unchanged += format_stats.get("unchanged", 0)
        total_errors += format_stats.get("errors", 0)
        click.echo(
            f"   {format_code}: +{format_stats['added']} "
            f"-{format_stats['removed']} "
            f"={format_stats['unchanged']} "
            f"errs={format_stats['errors']}"
        )

    click.echo("")
    click.echo(f"   Total: +{total_added} -{total_removed} ={total_unchanged} errs={total_errors}")


@asynccontextmanager
async def lifespan(app):
    """Gestionar ciclo de vida de la aplicación."""
    from rules_service.database import close_db, init_db, wait_for_database
    from rules_service.services.cache_service import close_cache

    init_db()
    if not await wait_for_database():
        logger.error(
            "PostgreSQL no respondió tras los reintentos; el servicio arranca igual "
            "(/health es liveness puro; las requests fallarán hasta que la DB esté)"
        )
    yield
    await close_db()
    await close_cache()


def create_app():
    """Crear aplicación FastAPI."""
    from fastapi import FastAPI

    from rules_service.api.admin_routes import admin_router
    from rules_service.api.routes import health_router, router

    app = FastAPI(
        title="Rule Engine Service",
        description="Gestión de reglas de formatos, bans y validación de mazos",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.include_router(health_router)
    app.include_router(router)
    app.include_router(admin_router)

    @app.get("/")
    async def root():
        """Endpoint raíz."""
        return {
            "service": "rules-service",
            "version": "0.1.0",
            "status": "running",
            "timestamp": datetime.now(UTC).isoformat(),
        }

    return app


app = create_app()


if __name__ == "__main__":
    cli()
