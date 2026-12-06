# ⚠️ Archivo educativo — no usar en producción

Este repositorio se publica **tal como quedó**, como parte de la colección
[«Cómo NO usar la IA»](https://github.com/como-no-usar-la-ia): un museo de
anti-patrones sobre lo que ocurre cuando un sistema grande queda en manos de
agentes de IA sin los controles adecuados.

- **No lo uses en producción.** Credenciales, hosts y datos personales fueron
  reemplazados por placeholders, así que lo más probable es que no funcione.
- **Sin soporte ni mantenimiento.** Las ramas y el historial se conservan a propósito.
- Licencia: [AGPL-3.0](LICENSE). Las marcas y los materiales de terceros
  pertenecen a sus dueños.

---

# Rule Engine Service

Microservicio de gestión de reglas de formatos, cartas prohibidas y validación de mazos para el sistema Multi-TCG Card Collection Management.

## Estado

**Versión:** 0.1.0 | **Puerto:** 8007 | **Última actualización:** 2026-03-02
**Tests:** 89 pasando | **Fase actual:** 4.1+4.1b+4.5 ✅ | **Siguiente:** Fase 4.2 (validate-deck)

## Características implementadas

- **Formatos por juego** — lista y detalle de formatos (Standard, Modern, Commander, etc.)
- **Cartas prohibidas** — consulta de banned/restricted por formato
- **Legalidad de carta** — estado en todos los formatos de un juego de un vistazo
- **Seed idempotente** — 2 juegos, 7 formatos MTG, constraints de Commander precargados
- **Sin NATS** — servicio HTTP puro, solo PostgreSQL

## Características pendientes

- `POST /rules/{game}/validate-deck` — validación completa de mazos (Fase 4.2)
- Integración con BFF y Library (Fase 4.3)
- Sync de bans desde Scryfall API (Fase 4.4)
- Admin endpoints + cache Redis (Fase 4.4)

## Stack

- Python 3.11+
- FastAPI + Uvicorn
- SQLAlchemy 2.0 (async) + asyncpg
- PostgreSQL
- Pydantic v2

## Estructura

```
microservices/rules/
├── Dockerfile
├── pyproject.toml
├── README.md
├── src/
│   └── rules_service/
│       ├── main.py              # FastAPI app + CLI (serve, seed-data, health)
│       ├── config.py            # Settings (env prefix: RULES_)
│       ├── database.py          # AsyncSession + Base declarativa
│       ├── api/
│       │   ├── routes.py        # Endpoints HTTP
│       │   ├── schemas.py       # Request/Response Pydantic models
│       │   └── dependencies.py  # DbSessionDep
│       ├── db/
│       │   ├── models.py        # RuleGame, RuleFormat, RuleBannedCard, etc.
│       │   └── repository.py    # Operaciones de lectura (RulesRepository)
│       └── services/
│           └── seed_service.py  # Seed inicial idempotente
└── tests/
    └── unit/
        ├── test_models.py
        ├── test_repository.py
        ├── test_routes.py
        ├── test_schemas.py
        └── test_seed_service.py
```

## Instalación

```bash
cd microservices/rules
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## CLI

```bash
# Iniciar servidor HTTP
python -m rules_service.main serve

# Insertar datos iniciales (idempotente, seguro de repetir)
python -m rules_service.main seed-data

# Health check
python -m rules_service.main health
```

Con el paquete instalado como script:
```bash
rules-service serve
rules-service seed-data
```

## API HTTP

Base URL: `http://localhost:8007`

### Health

```
GET /health
```
```json
{
  "status": "healthy",
  "service": "rules-service",
  "version": "0.1.0",
  "timestamp": "2026-03-02T18:00:00Z"
}
```

---

### Listar formatos de un juego

```
GET /rules/{game}/formats
```

| Parámetro | Tipo | Ejemplo |
|-----------|------|---------|
| `game` | path | `mtg`, `lairen` |

**Respuesta:**
```json
{
  "game": "mtg",
  "formats": [
    {
      "code": "standard",
      "name": "Standard",
      "description": "Cartas de los últimos ~2 años (rotación anual)",
      "min_cards": 60,
      "max_cards": null,
      "max_copies": 4,
      "is_singleton": false,
      "banned_count": 12
    },
    {
      "code": "commander",
      "name": "Commander",
      "description": "Formato multiplayer singleton de 100 cartas con comandante legendario",
      "min_cards": 100,
      "max_cards": 100,
      "max_copies": 1,
      "is_singleton": true,
      "banned_count": 58
    }
  ]
}
```

---

### Detalle de un formato

```
GET /rules/{game}/formats/{format}
```

```json
{
  "code": "commander",
  "name": "Commander",
  "description": "Formato multiplayer singleton de 100 cartas con comandante legendario",
  "min_cards": 100,
  "max_cards": 100,
  "max_copies": 1,
  "is_singleton": true,
  "is_active": true,
  "banned_count": 58,
  "legal_sets": null,
  "banned_date_cutoff": null
}
```

---

### Cartas prohibidas de un formato

```
GET /rules/{game}/banned/{format}
```

```json
{
  "game": "mtg",
  "format": "standard",
  "banned": [
    {
      "canonical_name": "The One Ring",
      "ban_type": "banned",
      "reason": "Too dominant in midrange decks",
      "announced_date": "2024-06-24",
      "effective_date": "2024-07-08"
    }
  ],
  "total": 1
}
```

`ban_type` puede ser: `banned`, `restricted`, `suspended`

---

### Legalidad de una carta en todos los formatos

```
GET /rules/{game}/legality/{card_name}
```

```
GET /rules/mtg/legality/Lightning%20Bolt
```

```json
{
  "card_name": "Lightning Bolt",
  "game": "mtg",
  "legalities": [
    { "format_code": "legacy",    "format_name": "Legacy",    "status": "legal",    "ban_reason": null },
    { "format_code": "modern",    "format_name": "Modern",    "status": "legal",    "ban_reason": null },
    { "format_code": "pauper",    "format_name": "Pauper",    "status": "legal",    "ban_reason": null },
    { "format_code": "pioneer",   "format_name": "Pioneer",   "status": "banned",   "ban_reason": "Too powerful in aggressive strategies" },
    { "format_code": "standard",  "format_name": "Standard",  "status": "legal",    "ban_reason": null },
    { "format_code": "vintage",   "format_name": "Vintage",   "status": "legal",    "ban_reason": null },
    { "format_code": "commander", "format_name": "Commander", "status": "legal",    "ban_reason": null }
  ]
}
```

`status` puede ser: `legal`, `banned`, `restricted`

---

### Validación de mazos _(pendiente Fase 4.2)_

```
POST /rules/{game}/validate-deck
```

```json
// Request
{
  "format_code": "standard",
  "cards": [
    { "canonical_name": "Lightning Bolt", "quantity": 4 },
    { "canonical_name": "The One Ring",   "quantity": 1 },
    { "canonical_name": "Mountain",       "quantity": 20 }
  ]
}

// Response
{
  "valid": false,
  "format": "standard",
  "errors": [
    {
      "code": "BANNED_CARD",
      "card_name": "The One Ring",
      "message": "The One Ring is banned in Standard",
      "severity": "error"
    }
  ],
  "warnings": [],
  "stats": { "total_cards": 25, "unique_cards": 3 }
}
```

## Modelo de datos

### Tablas

| Tabla | Descripción |
|-------|-------------|
| `rule_game` | Juegos soportados (`mtg`, `lairen`) |
| `rule_format` | Formatos de juego con sus parámetros (min/max cartas, copias, singleton) |
| `rule_format_constraint` | Reglas específicas por formato (color identity, commander __REDACTADO_AUTH__) |
| `rule_banned_card` | Cartas prohibidas/restringidas por formato |
| `rule_card_limit` | Límites especiales de copias por carta (ej: Seven Dwarves = 7) |

### Datos precargados

| Entidad | Datos |
|---------|-------|
| Juegos | `mtg` (Magic: The Gathering), `lairen` (Lairen TCG) |
| Formatos MTG | standard, pioneer, modern, legacy, vintage, commander, pauper |
| Constraints Commander | `color_identity`, `commander_required` |
| Bans | Vacío — se cargan vía sync (Fase 4.4) |

## Configuración

Variables de entorno (prefijo `RULES_`):

```bash
# Base de datos (sin prefijo, compartida)
DATABASE_URL=postgresql+asyncpg://__REDACTADO_URL_CON_CREDENCIAL_DE_MICROSERVICES_SEAR__@localhost:5432/mtcg

# API
RULES_API_PORT=8007          # Puerto del servidor (default: 8007)
RULES_LOG_LEVEL=INFO         # Nivel de log (default: INFO)
RULES_LOG_FORMAT=json        # Formato de log: json | text (default: json)
RULES_HTTP_TIMEOUT=10        # Timeout HTTP cliente en segundos (default: 10)

ENVIRONMENT=development      # development | staging | production
```

## Tests

```bash
cd microservices/rules
source .venv/bin/activate

# Todos los tests
pytest tests/ -q

# Con detalle
pytest tests/ -v

# Un módulo específico
pytest tests/unit/test_routes.py -v
pytest tests/unit/test_seed_service.py -v

# Con cobertura
pytest tests/ --cov=src/rules_service --cov-report=term-missing
```

**Desglose por archivo:**

| Archivo | Tests | Qué cubre |
|---------|-------|-----------|
| `test_models.py` | ~15 | Validaciones de modelos SQLAlchemy |
| `test_repository.py` | ~20 | Operaciones de lectura del repository |
| `test_routes.py` | ~25 | Endpoints HTTP (mocks de DB) |
| `test_schemas.py` | ~10 | Serialización/deserialización Pydantic |
| `test_seed_service.py` | 19 | Estructura de datos del seed |

## Docker

```bash
# Build
cd infra
docker compose -f docker-compose.yml -f docker-compose.services.yml build rules

# Levantar solo este servicio
docker compose -f docker-compose.yml -f docker-compose.services.yml up rules -d

# Seed en contenedor (después de que la DB tenga las migraciones)
docker exec mtcg-rules python -m rules_service.main seed-data

# Logs
docker logs mtcg-rules -f

# Levantar todo
make full
```

## Migración de DB

La migración `e1a2b3c4d5e6` (en `infra/alembic/`) crea las 5 tablas.

```bash
# Aplicar en dev
cd infra && make alembic-upgrade

# Aplicar en test
cd infra && make alembic-upgrade-test
```

## Roadmap

| Fase | Estado | Descripción |
|------|--------|-------------|
| 4.1 — Core | ✅ | Modelos, repository, API básica, 70 tests |
| 4.1b — Infra | ✅ | Alembic, Dockerfile, docker-compose, Makefile |
| 4.5 — Seed | ✅ | Datos iniciales MTG + CLI seed-data |
| 4.2 — Validación | ⏳ | MTGRuleValidator + POST /validate-deck |
| 4.3 — Integración | ⏳ | RulesServiceClient en BFF, reemplazar DeckValidator en Library |
| 4.4 — Sync + Admin | ⏳ | ScryfallBanSync, admin endpoints, cache Redis |

Spec completa: [`docs/RULE_ENGINE_SERVICE_SPEC.md`](../../docs/RULE_ENGINE_SERVICE_SPEC.md)
