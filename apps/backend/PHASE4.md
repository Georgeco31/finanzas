> **Registro histórico.** El estado de cierre y las instrucciones vigentes están en [README](../../README.md) y `docs/CIERRE_GITHUB.md`. Los estados «servicios iniciados» y resultados de esta fase corresponden a su fecha.

# Finanzas AI v2.0 — Fase 4, backend SSE local

**Actualización Fase 4R:** el esquema vigente es 5. Consultar [PHASE4R.md](PHASE4R.md)
para la migración explícita, cierre atómico, recuperación de huecos y retención; sus garantías
sustituyen las descripciones anteriores de esos mecanismos.

Sin frontend, streaming de archivos, cambios visuales ni cambios de Gemini/herramientas.
Agno fijado a 3.1.8. La única entrada soportada sigue siendo `scripts/start_finanzas.py`.
La preparación de clave, TLS y GOOGLE_API_KEY se conserva en PHASE3R.md. El esquema vigente
es **4**; para una copia en 3 ejecutar primero `scripts/migrate_phase4.py`, que respalda.
No se requiere repetir la migración en la base entregada. No hay migración al arrancar.

```mermaid
sequenceDiagram
    participant UI as Next.js futuro
    participant BFF as FastAPI autenticado
    participant DB as app.db
    participant OS as AgentOS privado
    participant AI as Gemini y herramientas existentes
    UI->>BFF: POST mensaje + cookie + CSRF + Idempotency-Key
    BFF->>DB: Reservar run_id, usuario, sesión, huella y estado
    BFF-->>UI: 202 + run_id
    BFF->>OS: Form stream=true, background=true, JWT mínimo
    OS->>DB: Reclamar envío una sola vez
    OS->>AI: Ejecutar una vez
    OS-->>BFF: SSE nativo con event_index
    BFF->>DB: Eventos públicos filtrados + último índice nativo
    UI->>BFF: GET /events, Last-Event-ID opcional
    BFF-->>UI: SSE del journal autorizado
    BFF->>OS: GET resultado + Sessions API
    BFF->>DB: Snapshot final y estado verificado
    BFF-->>UI: snapshot + completed/failed/cancelled
```

El colector es independiente de la conexión del navegador. Desconectar un lector no
cancela la ejecución ni provoca un nuevo envío. El navegador nunca recibe un JWT interno
ni accede al puerto de AgentOS. Las respuestas nativas no se reenvían crudas.

## Contratos reales comprobados

Código instalado: `agno/os/routers/agents/router.py`, `agno/os/utils.py`,
`agno/os/middleware/user_scope.py`, `agno/run/agent.py` y `agno/os/event_streams/in_memory.py`.

- `POST /agents/finanzas-ai/runs`: formulario message/session_id/run_id/stream/background.
  run_id adicional se pasa mediante get_request_kwargs al arun real; comprobado contra SDK.
- `background=true, stream=true`: respuesta SSE con event_index, productor desacoplado y
  buffer en memoria. Se eligió tras probarlo con Agent real, modelo controlado y SQLite temporal.
- `POST /agents/finanzas-ai/runs/{run_id}/resume`: formulario session_id y last_event_index.
  Devuelve índices estrictamente posteriores al cursor, más metadatos replay/catch_up/subscribed.
- `GET /agents/finanzas-ai/runs/{run_id}?session_id=...`: resultado persistido. Exige tanto
  permiso específico de lectura como de ejecución en la versión instalada.
- `POST /agents/finanzas-ai/runs/{run_id}/cancel?session_id=...`: solicita cancelación; no
  implica que una herramienta/proveedor haya terminado inmediatamente.

Los JWT de ejecuciones tienen solo `agents:finanzas-ai:read` y `agents:finanzas-ai:run`.
Los demás clientes mantienen los tres permisos anteriores. El receptor sigue exigiendo
exp/sub/aud/iss/scopes/iat/nbf/jti, HS256 y duración máxima de 60 segundos. Admin y comodines
siguen prohibidos. Resume usa un JWT nuevo, no reutiliza uno vencido.

## Endpoints públicos nuevos

Prefijo `P=/api/agents/finanzas-ai/conversations/{session_id}/runs`.

| Método | Ruta | Entrada | Resultado |
|---|---|---|---|
| POST | P | JSON `{message}` + Idempotency-Key UUID-v4 | 202: run_id/session_id/state/content/error/verified |
| GET | P/{run_id} | Cookie | Estado y contenido actual autorizado |
| GET | P/{run_id}/events | Cookie, after=-1..2047 o Last-Event-ID | Journal SSE con cursor público |
| POST | P/{run_id}/recover | JSON `{}`, cookie y CSRF | 202: recuperación del mismo run, nunca otro mensaje |
| POST | P/{run_id}/cancel | JSON `{}`, cookie y CSRF | 202: intención de cancelar o estado terminal ya confirmado |

Los POST requieren Origin exacto, JSON y X-CSRF-Token. El cuerpo solo acepta message,
no user_id, run_id, session_id, opciones del modelo, background ni metadatos arbitrarios.
Los IDs de ruta son UUID-v4 y cada operación vuelve a comprobar usuario/sesión/agente/run.
Las queries desconocidas se rechazan. Una sesión ajena, histórica o borrada produce 404.

## Contrato SSE para el futuro frontend

Cada frame público lleva `id` entero, `event` y JSON en `data`. Campos comunes:
`type`, `run_id`, `session_id`, `event_id`. Ejemplo:

```text
id: 4
event: content
data: {"type":"content","delta":"Hola","run_id":"UUID","session_id":"UUID","event_id":4}

```

| type / event | Datos específicos |
|---|---|
| status | state y, cuando corresponde, activity=processing |
| content | delta visible; concatenar solo estos deltas |
| tool | activity=search/knowledge/calculation/tool; state=started/completed/failed |
| snapshot | content y state; **reemplazar** el texto acumulado, no concatenarlo |
| completed | state=completed y mensaje comprensible |
| failed | state=failed y mensaje genérico |
| cancelled | state=cancelled |
| error | code y mensaje público, sin error/trace remoto |

RunStarted/RunContinued se proyectan como actividad; RunContent como delta; RunContentCompleted
no duplica texto; RunCompleted/RunError/RunCancelled se confirman con la persistencia antes
de declararse terminales. RunPaused se reconoce como paused y requiere atención. No se
implementa aprobación de herramientas ni POST /continue: recuperar SSE no autoriza acciones
HITL ni vuelve a ejecutar herramientas.

Los ToolCallStarted/Completed/Error se clasifican por categoría, sin exponer nombre crudo,
argumentos, resultados o errores internos. ToolCallCompleted con tool_call_error también
se representa como fallo. Una consulta search_knowledge_base es knowledge, no búsqueda web.
Eventos nuevos con identidad válida generan actividad genérica; formatos ambiguos o
malformados provocan recuperación segura. replay/catch_up/subscribed se validan por su
esquema distinto y no se copian al navegador. Reasoning, tokens, prompts, metadata, claves
y datos privados adicionales se descartan antes de escribir el journal.

El parser SSE usa decodificación UTF-8 incremental y líneas event/data/id/comentarios,
CR/LF/CRLF, BOM, datos multilínea y delimitador vacío. No busca llaves JSON. Se decodifica
JSON únicamente después de completar el frame. EOF parcial/UTF-8 inválido se trata como
interrupción. Frames de hasta 64 KiB y chunks de hasta 256 KiB; memoria acotada.

## Idempotencia y recuperación

- Una clave de mensaje, asociada al usuario y a la huella sesión+texto, reserva un run_id
  estable antes de contactar AgentOS. Repetirla devuelve el mismo run; cambiar cuerpo/sesión
  usando esa clave devuelve 409.
- sent se persiste antes del posible envío. El receptor reclama remote_claimed con CAS
  antes de invocar Agno; un segundo POST del mismo run devuelve 409.
- Tras un envío incierto, solo se consulta el resultado o se llama /resume. Nunca se
  reenvía message, ni se emite un segundo run_id silenciosamente.
- El journal tiene su propia secuencia pública durable. Agno recibe exclusivamente el
  último native event_index ya persistido como last_event_index; nunca el cursor público.
  Los índices nativos repetidos se ignoran sin duplicar deltas.
- Ante EOF/error se consulta el run persistido. completed exige coincidencia del contenido
  final con la última respuesta visible de Sessions API; solo entonces verified=true y se
  emite snapshot/completed. En failed/cancelled, verified confirma el estado persistido;
  el texto anterior se considera parcial, no una respuesta completada. Si no hubo aceptación
remota, cancelación/expiración pueden confirmarse localmente con CAS que impide un POST tardío.
- Un reinicio del BFF marca colectores activos como uncertain y su worker intenta recuperar
  el mismo run. Tras tres recuperaciones fallidas pasa a unrecoverable, sin autoenvío.
- Estados: pending, active, uncertain, cancelling, completed, failed, cancelled, paused y
  unrecoverable. Los estados no resueltos bloquean otro mensaje, renombrado o eliminación
  en esa conversación. No se declara terminación de un productor desconocido por conveniencia.
- Antes de remote_claimed, cancelar es una transacción local que impide un POST tardío.
  Después, se guarda la intención y se usa la API de cancelación; el estado terminal se
  confirma posteriormente. Cancelar una ejecución terminada es repetible.

**Límite comprobado:** el buffer predeterminado de Agno es en memoria y necesita un solo
worker. Sobrevive al cierre de la conexión HTTP, pero no a reiniciar AgentOS. Si el resultado
final ya está persistido, puede reconstruirse; no se promete reconstruir todos los eventos
ni continuar una ejecución activa perdida tras reiniciar AgentOS. unrecoverable requiere
revisión segura; no hay una API para inventar un estado terminal o reenviar el mensaje.

## Límites y operación

- 10 mensajes nuevos por usuario/minuto; máximo 2 runs no resueltos por usuario y 8 globales.
- Un run no resuelto por conversación; idempotencia no consume cupo extra al repetirse.
- Mensaje de hasta 3000 caracteres, sujeto además al límite JSON existente de 4096 bytes.
- Contenido visible de hasta 65536 bytes; journal de hasta 2048 eventos / 1 MB por run.
  Se reserva espacio del journal para snapshot/estado final. Los excesos pasan a recuperación.
- Presupuesto de ejecución/colector: 120 segundos. Al vencer se solicita cancelación;
  una herramienta/proveedor puede no detenerse de inmediato. Si no se confirma, queda
  unrecoverable y no se desbloquea como si hubiera terminado.
- Dos lectores SSE simultáneos por usuario, conexiones de hasta 125 segundos y heartbeat
  cada 10 segundos. Logout/expiración/propiedad se revalidan al leer/enviar frames.
- `Cache-Control: no-store`, `Vary: Cookie` y `X-Accel-Buffering: no`; sin Content-Length.
  El futuro proxy Next.js debe retransmitir el cuerpo incremental sin buffering/caché ni
  compresión que agrupe eventos, conservar cookies/Origin y no llamar AgentOS directamente.
  Cerrar el lector no cancela el run: hay que usar POST /cancel.
- Launcher con un worker por proceso y rechazo de WEB_CONCURRENCY distinto de 1. No se
  añade Redis ni otro servicio, y no se adopta la cola durable/auto-reintentos de Agno.
- Logs privados Agno: mensajes informativos/debug omitidos y warnings/errores genéricos,
  sin argumentos, resultados ni traceback. Se verificó también en un proceso nuevo.

## Probar localmente

La preparación de TLS/clave/Google y el arranque siguen el procedimiento único del README:

```sh
.venv/bin/python scripts/start_finanzas.py --check
.venv/bin/python scripts/start_finanzas.py
```

En otra terminal/cliente HTTP propio, obtener CSRF, registrar/login, crear una conversación
con su clave de idempotencia y POST a P con otra clave de mensaje. Abrir P/{run_id}/events
con el mismo jar de cookies. Reanudar con Last-Event-ID del journal público o POST /recover.
No ejecutar esos pasos sobre IDs antiguos. No se crearon cuentas reales de demostración.

Para probar sin credenciales ni consumo de Gemini:

```sh
RUN_LOCAL_HTTP_TESTS=1 .venv/bin/python -m pytest apps/backend/tests -q
```

Se usan modelos y herramientas controlados, APIs/middleware Agno reales y bases temporales.
El test TCP corta una respuesta SSE activa, reanuda desde índice y cancela sin una segunda
invocación del modelo. Ninguna escritura de prueba se dirige a las bases reales.

## Pendientes

HTTPS real del BFF/navegador, atomicidad de registro y enumeración de correos permanecen
pendientes de Fase 2. No se validó el modelo Gemini real ni herramientas web en vivo: se
preservaron sin cambios. No hay pruebas de carga, política de retención/purga ni recuperación
garantizada de productores tras caída de AgentOS. Locks requieren disco local compartido,
macOS/Linux y procesos administrados por el launcher. Fase 5 no está autorizada.
