# Backend FastAPI de Finanzas AI v2.0

Guías vigentes: [README de instalación](../../README.md) y [guía técnica](../../docs/GUIA_TECNICA.md).

El esquema actual es **5**. El arranque soportado, desde la raíz y tras preparar una instalación nueva, es:

```sh
.venv/bin/python scripts/start_finanzas.py --check
.venv/bin/python scripts/start_finanzas.py
```

El lanzador inicia AgentOS privado en 127.0.0.1:7777 y FastAPI HTTPS en localhost:8443. No ejecutar uvicorn ni agentos.py directamente. Las migraciones existentes requieren respaldo previo; setup_local.py solo sirve para persistencia nueva.

```sh
RUN_LOCAL_HTTP_TESTS=1 .venv/bin/python -B -m pytest apps/backend/tests -q
```

Los informes PHASE* se conservan como registros históricos, no como instrucciones actuales.
