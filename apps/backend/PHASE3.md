> **Registro histórico.** El estado de cierre y las instrucciones vigentes están en [README](../../README.md) y `docs/CIERRE_GITHUB.md`. Los estados «servicios iniciados» y resultados de esta fase corresponden a su fecha.

> DOCUMENTO HISTÓRICO, NO USAR PARA ARRANQUE. Fase 3R sustituye este procedimiento.
> Única guía vigente: [PHASE3R.md](PHASE3R.md). Los arranques manuales siguientes ya se rechazan.

# Finanzas AI v2.0 — Fase 3

Integración de backend para desarrollo local. No hay frontend nuevo, streaming, ejecución
de agentes, migración histórica ni cambios al modelo Gemini, herramientas o instrucciones
financieras. Fase 4 pendiente de aprobación y auditoría.

## Decisiones de seguridad

- `app.db` contiene un registro de propiedad propio (`conversation_links`); no se agregan
  columnas ni se modifican tablas internas de Agno para autorizar conversaciones.
- `owner_id` es el ID estable de `users.id`, extraído de la sesión autenticada. Ningún
  endpoint admite `user_id`, `session_id` o `agent_id` en cuerpos de creación/renombrado.
  Las consultas desconocidas también se rechazan. El agente permitido es `finanzas-ai`.
- UUID v4 de conversación generado exclusivamente en servidor. La autorización exige la
  combinación exacta de sesión, propietario y agente, además de estado `active`.
- Antes de leer, renombrar o eliminar se comprueba el registro local. Una sesión ajena,
  inexistente, eliminada lógicamente o histórica sin registro devuelve el mismo 404 y no
  provoca una llamada a AgentOS. No hay importación automática de sesiones remotas.
- Cada respuesta remota se valida: `session_id`, `agent_session_id`, `agent_id` y `user_id`
  deben coincidir. Renombrado comprueba la identidad remota antes y después de modificar.
- Solo se devuelve una proyección de nombre y texto visible de mensajes user/assistant.
  Se descartan prompts de sistema, mensajes de herramientas, metadata, estado, configuración
  del modelo, identificadores de DB y propietario. No se devuelven respuestas remotas crudas.
- Las rutas nuevas conservan CSRF, cookies Secure/HttpOnly/SameSite=Strict, límite global
  de solicitudes y expiración. Su actividad autenticada actualiza la inactividad de sesión.

## Contratos reales de Agno 3.1.8

Verificados contra los archivos instalados `agno/os/routers/session/session.py`,
`agno/os/schema.py`, `agno/os/routers/agents/router.py`, `agno/os/middleware/jwt.py`,
`agno/os/middleware/user_scope.py`, `agno/os/authz/authorization.py` y `agno/os/scopes.py`.
También se consultó el OpenAPI del servicio existente en 127.0.0.1:7777, sin mutaciones.

| API interna real | Contrato usado |
|---|---|
| `GET /agents/finanzas-ai` | Detalle de agente, reducido por el BFF a ID/nombre permitidos |
| `POST /sessions?type=agent` | JSON `session_id`, `agent_id`, `user_id`, `session_name`; 201 |
| `GET /sessions/{id}?type=agent&user_id={owner}` | Detalle que se valida contra los cuatro identificadores |
| `POST /sessions/{id}/rename?type=agent&user_id={owner}` | JSON `session_name`; devuelve detalle |
| `GET /sessions?type=agent` | Usado para comprobar aislamiento nativo en pruebas; no se publica al navegador |
| `DELETE /sessions/{id}` | Destructivo en Agno: **no se usa ni se permite en el perímetro privado** |

La lista pública se obtiene del registro de propiedad paginado y se hidrata mediante
lecturas individuales autorizadas de Sessions API. Nunca se muestra una lista remota
sin intersección con la propiedad local.

Una clave estática `OS_SECURITY_KEY` no aporta un `sub` por usuario. El nuevo servidor
privado usa `Authorization`, JWT HS256, audience `finanzas-agentos-private`, issuer
`finanzas-backend`, RBAC y `user_isolation=True`. El JWT interno dura 60 segundos y tiene
solo `agents:finanzas-ai:read`, `sessions:read`, `sessions:write`; no admin, run ni delete.
El `sub` procede exclusivamente de la sesión del BFF. Agno fuerza y filtra el propietario
por ese `sub`, aunque alguien altere `user_id` en una petición interna.

El perímetro ASGI privado exige una IP de cliente loopback y deniega Origin/Fetch Metadata
de navegador, WebSocket, rutas fuera de la lista permitida, documentación, ejecución y
borrado físico. No almacena el cuerpo de las respuestas, para permitir un transporte SSE
posterior sin implementarlo en esta fase. Desactiva CORS y añade `no-store`.
`GET /internal/contract` exige JWT válido y confirma versión/aislamiento/perímetro; el
cliente lo comprueba antes de operaciones remotas y rechaza el servicio anterior sin ese
contrato. El contrato es propio; las operaciones de agentes/sesiones son las APIs reales.

El cliente solo admite un origen HTTP numérico `127.0.0.1` con puerto explícito, no usa
proxies de entorno, no sigue redirecciones, limita respuestas a 2 MB y aplica timeouts de
conexión/lectura. Su clave se excluye del repr. Los errores externos se traducen a 404/503
constantes, sin devolver cuerpos, cabeceras ni detalles de excepciones internas.

Referencias:
[Agno Auth Middleware](https://docs.agno.com/agent-os/middleware/jwt),
[Agno Security & Auth](https://docs.agno.com/features/security-and-auth).
La implementación y las pruebas se fijan a la versión instalada, no a contratos inferidos.

## Endpoints públicos del BFF

Las cinco rutas `/api/auth/*` de Fase 2 se conservan.

| Método | Ruta | Entrada | Salida |
|---|---|---|---|
| GET | `/api/agents` | Cookie autenticada | `{agents:[{id,name}]}` |
| POST | `/api/agents/{agent_id}/conversations` | `{name}` | 201, conversación |
| GET | `/api/agents/{agent_id}/conversations` | `limit=1..50`, `offset=0..10000` | `{conversations,limit,offset}` |
| GET | `/api/agents/{agent_id}/conversations/{session_id}` | Sin cuerpo | Conversación |
| PATCH | `/api/agents/{agent_id}/conversations/{session_id}` | `{name}` | Conversación |
| DELETE | `/api/agents/{agent_id}/conversations/{session_id}` | `{}` | 204, eliminación lógica |

Conversación: `{session_id, agent_id, name, messages:[{role, content}]}`. El nombre tiene
1–120 caracteres, sin controles, y se recortan espacios exteriores. Los modelos rechazan
campos adicionales. POST/PATCH/DELETE requieren JSON, Origin exacto y `X-CSRF-Token`.

Eliminar cambia solo `conversation_links.state` a `deleted`. La conversación y sus runs
permanecen en Agno. El borrado lógico satisface la restricción de no eliminar datos;
no existe endpoint de restauración ni de purga en esta fase.

## Migración y conservación

Se ejecutó `scripts/migrate_phase3.py`: primero crea y verifica un respaldo consistente,
luego aplica una transacción aditiva sobre `app.db`, versión 1 → 2. Se agregan únicamente
`conversation_links` e índice `conversation_owner`. El arranque rechaza una base v1 hasta
que se ejecute explícitamente esa migración; una base nueva se inicializa en versión 2.

Respaldo anterior a la migración real:
`backups/phase2-20261029T171037473931Z/` (prefijo histórico del script de Fase 2).
Hay además un respaldo inicial de esta fase: `backups/phase2-20261029T170205347400Z/`.
Los snapshots SQLite incorporan el WAL y se verifican con `integrity_check`; se conservan
copias originales de WAL/SHM e índices Chroma y manifiesto de hashes/propietarios.

Una creación reserva primero una fila `pending`, crea la sesión remota y valida su
identidad; solo entonces marca `active`. Ante un fallo o una respuesta perdida permanece
inaccesible. No se reintenta POST automáticamente ni se elimina el posible dato remoto.
La conciliación de filas pendientes requiere una decisión posterior, nunca apropiación
de historiales. No hay transacción distribuida entre SQLite y AgentOS.

## Pruebas

```sh
.venv/bin/python -m pytest apps/backend/tests -q
RUN_LOCAL_HTTP_TESTS=1 .venv/bin/python -m pytest apps/backend/tests -q
```

La segunda variante habilita un servidor HTTP temporal en 127.0.0.1 con puerto libre,
Agno real y SQLite temporal. Se cierra al terminar. Ninguna prueba de escritura se dirige
al servicio 7777, `sesiones.db` real o ChromaDB. No se invoca ningún modelo ni herramienta.

Los dos usuarios se registran mediante autenticación real. Se comprueba creación propia,
listado privado, lectura/renombrado/eliminación ajenos denegados antes de I/O remoto,
IDs y agente manipulados, siete historiales sin dueño inaccesibles e intactos, cookies,
CSRF, aislamiento JWT nativo, restricción de issuer/audience/expiración/scopes, eliminación
lógica que conserva los datos, migración que preserva autenticación y respuestas seguras.
Dobles HTTP cubren 500, 401, redirección, JSON inválido, timeout y los cuatro identificadores
remotos discordantes. Los logs capturados no incluyen el secreto simulado ni la clave.

## Probar localmente después de la auditoría

1. **Detener el AgentOS antiguo de 7777 antes de usar los datos reales con la integración.**
   Su OpenAPI sigue accesible y no tiene el contrato privado; el BFF lo rechaza. No se ha
   detenido ni sustituido ese proceso durante esta entrega. No ejecutar el frontend viejo:
   conserva conexiones directas a AgentOS y aún no es el frontend autenticado del BFF.
2. Respaldar siempre antes de cambios de persistencia. `app.db` real ya está en esquema 2;
   no hace falta repetir su migración. Para otra copia en v1:
   `.venv/bin/python scripts/migrate_phase3.py`.
3. Usar el entorno financiero existente con Agno 3.1.8 y sus dependencias de Gemini,
   ChromaDB y herramientas. `requirements-dev.txt` añade las dependencias de las pruebas;
   no reemplaza la instalación completa preexistente del agente financiero.
4. Preparar una clave local aleatoria, sin sobrescribir una existente:

```sh
mkdir -p .runtime
chmod 700 .runtime
(umask 077; set -o noclobber; openssl rand -base64 48 > .runtime/agentos-signing.key)
```

En las dos terminales usar la misma clave; nunca enviarla al navegador ni usar NEXT_PUBLIC:

```sh
export AGENTOS_SIGNING_KEY="$(cat .runtime/agentos-signing.key)"
export AGENTOS_INTERNAL_URL=http://127.0.0.1:7778
unset JWT_VERIFICATION_KEY JWT_JWKS_FILE OS_SECURITY_KEY
```

5. Terminal privada, con `GOOGLE_API_KEY` disponible en su entorno habitual:

```sh
.venv/bin/python -m uvicorn apps.backend.private_agentos:create_private_app --factory \
  --host 127.0.0.1 --port 7778 --no-proxy-headers --no-access-log
```

El factory reutiliza el agente original, sin editarlo. Su importación ejecuta la preparación
preexistente de conocimientos (`skip_if_exists=True`); no se ejecutó ese arranque contra
persistencia real en las pruebas. No iniciar simultáneamente el servidor antiguo.

6. Terminal BFF: preparar y confiar en el certificado de desarrollo conforme al README de
   Fase 2. El ensayo de HTTPS real sigue pendiente; no se crearon certificados en esta fase.

```sh
APP_ORIGIN=https://localhost:8443 .venv/bin/python -m uvicorn apps.backend.main:app \
  --host 127.0.0.1 --port 8443 --no-proxy-headers --no-access-log \
  --ssl-keyfile .local-tls/key.pem --ssl-certfile .local-tls/cert.pem
```

Sin `AGENTOS_SIGNING_KEY` el BFF mantiene autenticación, pero el servicio de conversaciones
no tiene cliente interno habilitado; no se conecta automáticamente al AgentOS abierto.

7. Registrar dos usuarios por `/api/auth/register` utilizando bootstrap CSRF y jars de
   cookies separados. Crear una conversación por usuario con `{name}`; su `session_id`
   se devuelve en 201. Consultar la conversación del otro usuario debe producir 404.
   PATCH y DELETE deben llevar el token CSRF de su respectivo usuario. Estos pasos escriben
   solo conversaciones nuevas y nunca deben usar IDs históricos. La suite automatizada
   ya reproduce el flujo sin tocar datos reales.

## Pendientes y límites

- **Pendientes de Fase 2 conservados:** HTTPS real del BFF/navegador, atomicidad entre
  registro y emisión de sesión, y política de enumeración de correos por respuesta 409.
- Verificación de correo, recuperación, MFA, observabilidad y carga/multiproceso continúan
  pendientes. Los límites por email pueden causar bloqueo temporal dirigido.
- El aislamiento seguro depende de usar el nuevo entry point privado y retirar el anterior.
  Loopback/JWT protegen este desarrollo local; no son un diseño de despliegue remoto. Fuera
  de la misma máquina se necesitan TLS/mTLS o transporte equivalente, secretos y red privada.
- La clave HS256 es compartida entre procesos de confianza; quien la obtenga podría firmar
  identidades. Mantener permisos 0600, no registrar tokens y no habilitar debug de Agno/httpx.
- Fallos entre sistemas pueden dejar filas `pending`, sesiones remotas huérfanas o una
  operación remota completada sin respuesta. No hay conciliación ni borrado automático.
- El listado realiza hasta 50 lecturas remotas secuenciales; falta optimización/carga.
  Una conversación remota ausente/inconsistente hace fallar la página con error controlado.
- El borrado lógico no libera almacenamiento y no es borrado legal ni purga física.
- No hay permisos por conversación editables ni cesión de propiedad; una decisión de
  migración de las siete conversaciones permanece expresamente pendiente.
- **SSE reservado para Fase 4:** cliente interno asíncrono, IDs estables y autorización
  reutilizable permiten añadir un transporte de eventos; hoy no hay rutas de runs, scopes
  de ejecución ni streaming. Habrá que validar desconexión, cancelación y reautorización.
- No se hicieron commits, push, despliegues ni cambios de frontend; no se avanzó a Fase 4.
