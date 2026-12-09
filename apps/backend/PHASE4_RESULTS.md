> **Registro histórico.** El estado de cierre y las instrucciones vigentes están en [README](../../README.md) y `docs/CIERRE_GITHUB.md`. Los estados «servicios iniciados» y resultados de esta fase corresponden a su fecha.

# Entrega para auditoría — Fase 4

29 de octubre de 2026. Backend local de ejecución/SSE implementado. Detenido antes de Fase 5.
Arquitectura, endpoints, contrato y operación: [PHASE4.md](PHASE4.md).

## Arquitectura y contratos

Mensaje JSON autenticado + CSRF + clave → outbox durable en app.db → 202/run_id → colector
asíncrono → AgentOS privado con JWT → Gemini/herramientas existentes → parser SSE incremental
→ journal público filtrado. GET /events lee ese journal y revalida la sesión del lector.
El resultado final se contrasta con Agents API y Sessions API antes de emitir completed.

Agno 3.1.8 real comprobado. `background=true,stream=true` admite UUID de run preasignado,
produce event_index y mantiene el productor vivo al cerrar su conexión HTTP. /resume usa
last_event_index exclusivo y emite metadatos con esquemas propios: replay, catch_up,
subscribed. La prueba activa detectó y corrigió la necesidad de tratar esos metadatos
separadamente de RunContent. No se adoptó una cola durable ni un servicio Redis.

Los scopes mínimos de ejecución son agents:finanzas-ai:read y agents:finanzas-ai:run.
La prueba inicial detectó que GET de run también necesita permiso de lectura. El receptor
sigue rechazando admin, comodines, credenciales nativas alternativas y JWT sin claims.

## Endpoints añadidos

P = `/api/agents/finanzas-ai/conversations/{session_id}/runs`:

- POST P: `{message}`, Idempotency-Key; 202 y run_id estable.
- GET P/{run_id}: estado/contenido/error/verified.
- GET P/{run_id}/events: SSE, after o Last-Event-ID del journal público.
- POST P/{run_id}/recover: `{}`, recuperación del mismo run sin reenviar mensaje.
- POST P/{run_id}/cancel: `{}`, cancelación solicitada o estado terminal confirmado.

Todas las operaciones verifican sesión/propietario/agente/run; los POST conservan JSON,
Origin y CSRF. El frontend no puede elegir user_id/run_id ni configurar stream/background.
No hay proxy genérico ni rutas públicas crudas de AgentOS.

## Contrato de eventos

Campos comunes: type, run_id, session_id, event_id; id SSE = event_id durable.
Tipos: status, content(delta), tool(activity/state), snapshot(content/state), completed,
failed, cancelled y error(code/message). Un snapshot REEMPLAZA, no concatena, la respuesta.
Categorías de herramientas: search, knowledge, calculation, tool. No se emiten argumentos,
resultados, nombres internos, reasoning, prompts, claves, trazas o metadata remota.

RunStarted, RunContent, RunContentCompleted, RunCompleted, RunError, RunCancelled, RunPaused,
RunContinued y ToolCallStarted/Completed/Error tienen proyecciones explícitas o controladas.
ToolCallCompleted con error también se clasifica como fallo. Eventos desconocidos con
identidad válida generan actividad genérica; formatos ambiguos fallan hacia recuperación.

## Archivos creados

- apps/backend/sse.py — parser UTF-8/SSE incremental con límites.
- apps/backend/run_client.py — contratos Agents API de inicio/replay/consulta/cancelación.
- apps/backend/run_service.py — outbox, journal, cuotas, colector, reconciliación y cancelación.
- apps/backend/run_routes.py — API autenticada y entrega SSE reautorizada.
- apps/backend/private_logging.py — logs Agno filtrados sin detalles sensibles.
- apps/backend/tests/test_sse.py — 24 casos de protocolo.
- apps/backend/tests/test_run_contract.py — experimento del contrato Agno real.
- apps/backend/tests/test_runs.py — 26 casos funcionales/seguridad/recuperación.
- scripts/migrate_phase4.py — respaldo y migración aditiva de esquema 3 → 4.
- apps/backend/PHASE4.md y PHASE4_RESULTS.md — documentación e informe.

## Archivos modificados

- apps/backend/auth.py — esquema 4, servicio de runs, worker y montaje de rutas.
- apps/backend/agentos_client.py — JWT de ejecución mínimo y revisión de contrato 4.0.
- apps/backend/jwt_policy.py — admite solamente el nuevo permiso específico, sin admin/wildcards.
- apps/backend/private_agentos.py — rutas internas estrechas, propiedad en ledger y CAS de envío único.
- apps/backend/conversations.py — impide renombrar/eliminar sesiones con runs sin resolver.
- scripts/start_finanzas.py — esquema 4, un worker explícito y rechazo de WEB_CONCURRENCY múltiple.
- apps/backend/README.md — guía vigente.
- app.db — message_runs, run_events y sus índices; filas anteriores conservadas.

Los 132 casos anteriores permanecen sin editar. No se modificó agentos.py, frontend,
Gemini, ChromaDB ni herramientas financieras. No se instalaron nuevas dependencias.

## Pruebas ejecutadas

Última ejecución de la versión final del código:

```text
RUN_LOCAL_HTTP_TESTS=1 .venv/bin/python -m pytest apps/backend/tests -q
183 passed in 35.40s
```

Inventario: autenticación 29 + conversaciones 44 + Fase 3R 59 + parser SSE 24 + contrato
Agno 1 + ejecuciones 26 = 183. Son 51 casos nuevos. Tres variantes TCP están habilitadas
con la variable; sin ella se omiten explícitamente. No se midió cobertura por líneas.

### Cobertura de los requisitos

1. Streaming: Agent/AgentOS reales con modelo controlado; primer contenido antes del fin.
2. Fragmentación: tamaños 1..18 bytes, Unicode/BOM, CR/LF/CRLF, comentarios, id y multilínea.
3. Desconocidos: no se publica payload privado; identidad, dedup y límites comprobados.
4. Conexión perdida: errores previos a start, pérdida tras RunContent y corte TCP activo.
5. Reanudación: last_event_index y journal público distintos, deltas sin duplicación y
   una sola invocación del modelo. catch_up/subscribed probados en TCP activo.
6. 429/503: errores remotos controlados; además cuotas por usuario y lectores SSE.
7. Herramientas: ToolCallError sintético y herramienta real de prueba que falla dentro
   de Agno; ningún PRIVATE_TOOL_SECRET aparece en SSE ni en logs capturados.
8. Cancelación: activa por TCP, terminal repetible, previa a remote_claimed y durante
   preflight; el estado cancelado no puede reactivarse para enviar un mensaje tardío.
9. Multiusuario: Bob no puede consultar, leer eventos, recuperar o cancelar el run de Alice,
   ni combinar un run válido con otra sesión. Respuesta uniforme 404.
10. Reintentos: tres envíos concurrentes de la misma clave, un run y una invocación. Cambiar
    cuerpo usando esa clave produce 409; el receptor rechaza un segundo POST nativo.
11. Concurrencia: una ejecución por sesión, dos por usuario, streams limitados y controles
    de la fase anterior conservados. Renombrado/eliminación bloqueados durante incertidumbre.
12. Reconstrucción: deltas forman el texto y snapshot final lo confirma; eventos repetidos
    no duplican contenido. Excesos se rechazan y no se finge una respuesta completa.
13. Persistencia: respuesta final coincide con Sessions API; un colector nuevo recupera
    resultado persistido sin invocar el modelo otra vez. Migración conserva filas previas.
14. Conservación: hashes y propietarios reales verificados después de toda la suite/migración.

Los servidores TCP temporales terminan y sus bases son temporales. No se ejecutó Gemini,
DuckDuckGo ni herramientas financieras reales. La herramienta fallida es exclusiva del test.

## Idempotencia y estados de recuperación

run_id y sesión se guardan antes del envío; clave/huella se asocian al usuario. sent se
confirma antes del posible POST y remote_claimed se reclama atómicamente en el receptor.
Ante incertidumbre nunca se repite el mensaje: solo GET de resultado y /resume del mismo
run_id. Native event_index se confirma junto con el delta en SQLite antes de avanzar.

completed requiere estado terminal remoto y texto final coincidente con Sessions API.
failed/cancelled pueden conservar texto parcial; no se presenta como respuesta completa.
Si no se aceptó remotamente, una cancelación o expiración puede confirmarse localmente,
con CAS que impide un POST tardío. No se inventa un estado terminal remoto.

Tras tres recuperaciones fallidas se declara unrecoverable y se bloquea una nueva ejecución
sobre esa sesión hasta resolución segura. Cancelar tras remote_claimed es cooperativo;
el estado no se marca cancelled solo por recibir aceptación de la solicitud de cancelación.
El deadline de 120 segundos intenta cancelar; si no puede confirmar, no da por terminado
al productor. El frontend deberá mostrar incertidumbre, no un botón que reenvíe silenciosamente.

## Conservación y estado final real

Respaldo inicial Fase 4: backups/phase2-20261029T184835735694Z/.
Respaldo inmediatamente anterior al esquema 4: backups/phase2-20261029T191915149668Z/.

- 15/15 hashes originales coinciden: agentos.py, sesiones.db, WAL/SHM y todos los ChromaDB.
- Siete historiales, mismos IDs y propietarios NULL. Sin reasignación, borrado o migración.
- Filas users/sessions/rate_limits/conversation_links/creation_operations/archive idénticas
  al snapshot anterior a esquema 4. Conteos reales de usuarios/sesiones/conversaciones/runs/
  eventos = 0. No hay datos permanentes de prueba.
- app.db: esquema 4, integrity_check=ok, foreign_key_check sin violaciones.
- Ningún listener permanente en 7777/7778/8443 al finalizar. No se revivió el servidor antiguo.
- El backup no abre los originales protegidos en SQLite; usa una copia privada para preservar
  el ciclo de vida de WAL/SHM. No se restauraron ni eliminaron bases.

## Limitaciones pendientes

- Agno usa buffer en memoria, con un worker. Un corte HTTP fue recuperado realmente; un
  reinicio de AgentOS puede perder productor/eventos. Solo se garantiza recuperación del
  resultado que ya esté persistido y verificable; no se promete continuidad del productor.
- unrecoverable puede requerir intervención/decisión operativa. Se prefiere bloquear antes
  que duplicar costos o afirmar que un run desconocido terminó.
- Sin pruebas de carga, retención/purga ni soporte distribuido. Journal y contenido tienen
  límites; las respuestas grandes pueden requerir recuperación o quedar no recuperables.
- El proxy Next.js todavía no existe; deberá preservar flujo, cookies, Origin y política
  de caché. No se implementó frontend ni su renderizado Markdown.
- No se probó Gemini ni servicios web en vivo; se usaron dobles de modelo/herramientas y SDK
  real. No hay nuevas credenciales ni certificados reales de demostración.
- Siguen pendientes HTTPS real del BFF, atomicidad del registro y enumeración de correos.
- Logs privados intencionalmente genéricos reducen detalles diagnósticos para evitar fugas.
- El único arranque soportado sigue verificando política/puertos/clave/TLS y no tiene fallback.

Sin commit, push o despliegue. Sin Fase 5. Detenido para auditoría.
