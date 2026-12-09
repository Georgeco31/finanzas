> **Registro histórico.** El estado de cierre y las instrucciones vigentes están en [README](../../README.md) y `docs/CIERRE_GITHUB.md`. Los estados «servicios iniciados» y resultados de esta fase corresponden a su fecha.

# Entrega para auditoría — Fase 3, 29 de octubre de 2026

Implementación terminada para desarrollo local. Detenida antes de Fase 4.
Documentación de arquitectura, contratos y ejecución: [PHASE3.md](PHASE3.md).

## Archivos creados

- `apps/backend/agentos_client.py`: cliente HTTP interno asíncrono con JWT por usuario,
  timeouts, límites de respuesta, validación de identidad y proyección de datos permitidos.
- `apps/backend/conversations.py`: seis rutas públicas autenticadas, registro local de
  propiedad, protección IDOR y eliminación lógica sin borrar datos remotos.
- `apps/backend/private_agentos.py`: factory privado para AgentOS 3.1.8, JWT/RBAC,
  user_isolation, issuer/audience y perímetro ASGI que deniega navegador, clientes remotos,
  WebSocket y rutas destructivas.
- `apps/backend/tests/test_conversations.py`: 44 casos nuevos, incluyendo HTTP real opcional.
- `scripts/migrate_phase3.py`: respaldo consistente previo y migración aditiva de app.db.
- `apps/backend/PHASE3.md` y `apps/backend/PHASE3_RESULTS.md`: documentación y entrega.

## Archivos modificados

- `apps/backend/auth.py`: montaje de rutas, proveedor de cliente interno, actualización de
  actividad autenticada en rutas nuevas y soporte de esquema 2. Registro/login/logout,
  cookies, CSRF, Argon2id y límites anteriores conservan su comportamiento.
- `apps/backend/tests/test_auth.py`: la ruta `/api/agents`, que antes no existía, ahora debe
  devolver 401 sin autenticación; se actualiza esa expectativa. Se conservan los 29 casos.
- `apps/backend/requirements.txt`: httpx y PyJWT pasan a dependencias de runtime.
- `apps/backend/requirements-dev.txt`: fija Agno 3.1.8 con extras para pruebas reales.
- `apps/backend/README.md`: nota que enlaza a la documentación actual de Fase 3.
- `.gitignore`: excluye `.runtime/` para la clave interna local.
- `app.db`: versión 1 → 2, tabla `conversation_links` e índice, sin alterar filas previas.

No se editaron `agentos.py`, frontend, conocimientos ni funciones financieras. No se
instalaron nuevas dependencias durante Fase 3; se usó el entorno existente.

## Endpoints implementados

- `GET /api/agents`
- `GET /api/agents/{agent_id}/conversations`
- `POST /api/agents/{agent_id}/conversations`
- `GET /api/agents/{agent_id}/conversations/{session_id}`
- `PATCH /api/agents/{agent_id}/conversations/{session_id}`
- `DELETE /api/agents/{agent_id}/conversations/{session_id}` — eliminación lógica únicamente.

Las cinco rutas de autenticación anteriores permanecen disponibles. Solo se permite
`agent_id=finanzas-ai`. No se publica un proxy genérico, runs ni streaming.

## Pruebas ejecutadas

Última ejecución, con los controles finales de configuración, issuer/audience y scopes:

```text
RUN_LOCAL_HTTP_TESTS=1 .venv/bin/python -m pytest apps/backend/tests -q
73 passed in 11.99s
```

29 casos de autenticación y 44 nuevos de integración/seguridad. Sin la variable, la prueba
de red se omite explícitamente; el resto funciona en proceso. No se midió cobertura por
líneas ni se realizaron pruebas de carga. No se invocó Gemini ni otra API externa.

Agno 3.1.8 real, su middleware JWT y las Sessions/Agents APIs se ejecutaron con bases
SQLite temporales. Un servidor temporal en 127.0.0.1 y puerto libre permitió verificar
creación, lectura, renombrado y aislamiento a través de TCP real; se cerró al terminar.
La prueba no usa ni modifica el servicio existente ni la persistencia histórica.

Prueba HTTP adicional de solo lectura al proceso existente:

- `GET http://127.0.0.1:7777/openapi.json` → 200; métodos y rutas reales confirmados.
- `GET http://127.0.0.1:7777/internal/contract` → 404; no es el servidor privado nuevo.

No se enviaron POST/PATCH/DELETE al proceso existente.

## Evidencia de aislamiento

- Alice y Bob se registran mediante autenticación real y obtienen IDs estables diferentes.
- Cada uno crea su conversación; Agno almacena su ID de usuario autenticado como propietario.
- Cada listado contiene únicamente la conversación propia.
- Lectura, renombrado y eliminación de la conversación ajena devuelven 404, antes de contactar
  con AgentOS. El nombre y el contenido ajenos permanecen intactos.
- Agno también rechaza lectura/renombrado cruzados aun falsificando el user_id interno:
  manda el `sub` del JWT validado, gracias a `user_isolation=True`.
- Siete historiales simulados sin propietario rechazan las tres operaciones para ambos
  usuarios. Se comparan sus filas completas antes/después sin diferencias.
- Una sesión remota creada fuera del registro de propiedad permanece inaccesible incluso
  para un usuario cuyo ID coincide con el propietario remoto. No hay adopción implícita.
- Tras DELETE lógico, listado/consulta dejan de mostrarla y la sesión remota aún existe.
- Los errores 500/401, redirección, timeout, JSON inválido e identidades discordantes producen
  errores públicos constantes. Captura de logs sin el secreto simulado ni la clave interna.

## Conservación verificada al finalizar

Respaldo previo a la migración:
`backups/phase2-20261029T171037473931Z/`.

- 15/15 hashes de archivos protegidos coinciden con el respaldo inicial de Fase 2:
  agentos.py, sesiones.db, WAL/SHM y todos los archivos originales de los tres ChromaDB.
- Snapshot consistente: siete sesiones con los mismos identificadores y user_id NULL.
- Las filas de users/sessions/rate_limits en app.db coinciden con su respaldo anterior
  a migración. Conteos finales reales: usuarios 0, sesiones 0, límites 0, vínculos 0.
- app.db: esquema 2, integrity_check=ok, foreign_key_check sin violaciones, permisos 0600.
- No se borraron conversaciones ni bases; no se modificó la estructura interna de Agno.

## Condiciones operativas y riesgos pendientes

El proceso original en 127.0.0.1:7777 / [::1]:7777 sigue activo; no se reemplazó ni se detuvo.
No debe usarse como servidor de esta integración. Antes de usar datos reales, detenerlo e
iniciar el factory privado en 127.0.0.1:7778 siguiendo PHASE3.md. El cliente nuevo rechaza
el servicio antiguo por falta del contrato privado. El frontend anterior conserva llamadas
directas y todavía no forma parte del flujo autenticado.

No se inició un servidor permanente ni se generó una clave interna o certificado en datos
reales. La clave debe generarse localmente y compartirse solo entre los dos procesos.
El primer arranque privado reutiliza la inicialización original de conocimientos; ejecutar
ese arranque sobre datos reales es un paso manual posterior al respaldo.

Se conservan pendientes los tres hallazgos solicitados de Fase 2: ensayo real HTTPS del
BFF/navegador, atomicidad de registro/emisión de sesión y política de enumeración de emails.
El ensayo TCP interno de esta fase utiliza HTTP loopback y no resuelve el pendiente HTTPS.

También quedan conciliación manual de filas pending ante fallos entre sistemas, rendimiento
del listado con múltiples lecturas, carga/multiproceso, observabilidad, recuperación/MFA y
una política de custodia/rotación de secretos. El transporte loopback no habilita despliegue
remoto; para ello harían falta protección de transporte y red privada adicionales.

No hubo commit, push, despliegue, cambios de frontend ni avance automático a Fase 4.
