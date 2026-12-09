> **Registro histórico.** El estado de cierre y las instrucciones vigentes están en [README](../../README.md) y `docs/CIERRE_GITHUB.md`. Los estados «servicios iniciados» y resultados de esta fase corresponden a su fecha.

# Entrega para auditoría — Fase 4R

Fecha: 2026-10-29. Implementación local; no Fase 5, frontend, commit, push ni despliegue.
La base real no se migró ni se utilizó para pruebas. No hubo llamadas a Gemini real.

## Resultado final

222 pruebas aprobadas, cero fallos, errores u omisiones; 61,266 segundos.
Se ejecutaron con RUN_LOCAL_HTTP_TESTS=1: 183 pruebas anteriores conservadas sin modificar
sus archivos y 39 regresiones nuevas. Distribución:

| Archivo de pruebas | Casos aprobados |
|---|---:|
| test_auth.py | 29 |
| test_conversations.py | 44 |
| test_phase3r.py | 59 |
| test_run_contract.py | 1 |
| test_runs.py | 26 |
| test_sse.py | 24 |
| test_phase4r.py | 36 |
| test_phase4r_tcp.py | 3 |

Comando final:

```sh
PYTHONDONTWRITEBYTECODE=1 RUN_LOCAL_HTTP_TESTS=1 .venv/bin/python -B -m pytest apps/backend/tests -q -ra -p no:cacheprovider -o junit_family=legacy --basetemp=/private/tmp/finanzas-4r-release-tests --junitxml=/private/tmp/finanzas-4r-release-tests.xml
```

El XML conserva el resultado individual de cada caso y las métricas sintéticas. Una huella
de los archivos fuente, tomada durante esta ejecución y comparada al finalizar, comprueba
que no se alteró el código probado. Los primeros intentos encontraron restricciones de
sockets del sandbox y fallos en las pruebas ampliadas; se corrigieron el redondeo de la
reserva temporal y la liberación del iterador SSE ante desconexión. El resultado final
anterior corresponde al código entregado, no a esos intentos intermedios.

## Hallazgos corregidos y evidencia

| Hallazgo | Implementación | Pruebas |
|---|---|---|
| completed/verified sin cierre SSE | run_journal.Journal._finish/finish: una transacción BEGIN IMMEDIATE para snapshot, terminal, estado y resultado | test_terminal_transaction_rolls_back_every_interruption, tres puntos de fallo |
| Cierres heredados incompletos | repair + recover_startup/worker; conciliación real con Agents/Sessions; sin duplicar snapshot existente | test_legacy_terminal_repair_after_restart_and_sse_reconnect, sin snapshot y snapshot parcial |
| Finalización concurrente o caída | serialización SQLite, estado terminal inmutable y evento lógico único | test_two_os_processes_finalize_exactly_once; test_process_crash_rolls_back_then_fresh_backend_repairs, dos puntos de muerte real |
| Pérdida silenciosa de índices | consume mantiene prefijo contiguo y buffer persistente filtrado/acotado; resume usa cursor nativo | test_native_order_duplicate_and_replay_integrity; test_gap_buffer_survives_collector_restart; test_real_agno_resume_recovers_a_missing_native_content_event |
| Huecos irrecuperables | timeout explícito, native_event_gap, uncertain/unrecoverable; resultado final solo verificado con conciliación suficiente | test_gap_resume_or_explicit_unrecoverable; test_gap_timeout_and_terminal_ahead_of_missing_event; test_expired_native_events_can_verify_only_authoritative_final_content |
| Journal sin retención | purga por TTL, admisión por capacidad, 410, resultado final e idempotencia conservados | test_retention_explicit_expiry_final_result_and_idempotency; test_storage_pressure_rejects_new_work_without_deleting_history; test_database_capacity_threshold_rejects_admission |
| Carreras con lectores/limpieza | leases persistentes + transacciones de escritura; cierre explícito del iterador incluso si falla send ASGI | test_two_actual_tcp_readers_hold_cleanup_leases; test_retention_lease_and_concurrent_cleanup |
| Semántica de cancelación excesiva | plazo configurable; distinguir colector, ciclo de vida Agno y trabajo externo | test_real_remote_producer_outlives_local_deadline: thread controlado sigue trabajando después del plazo local |
| Journal público parcial | rechazo 503 sin saltar filas ausentes | test_missing_middle_public_frame_is_explicit_not_silently_skipped |
| Migración | esquema 5 explícito/aditivo con respaldo previo, sin autoactualización de bases existentes | test_populated_schema4_upgrade_preserves_results_and_auth |

## Secuencias nativas

| Entrada | Resultado |
|---|---|
| 0,1,2 | contenido 012; cursor nativo 2; prefijo íntegro |
| 0,2,1 | 2 queda en buffer; al llegar 1 se persiste 1 y después 2; contenido 012 |
| 0,2 sin 1 | cursor permanece en 0; recuperación desde 0; si falla, native_event_gap y no verificación inventada |
| 0,1,1,2 | contenido 012, sin duplicar el segundo 1 |
| 0,1,2,0,1,2 | replay sin nuevos deltas duplicados |
| terminal por delante del hueco | no se declara completed desde ese evento adelantado |
| buffer remoto ya insuficiente | solo puede verificarse contenido final coincidente con Sessions; events_complete=false |
| buffer local lleno, llega el índice ausente | se procesa directamente y se drena el buffer sin excederlo |

Además, un test TCP elimina un RunContent nativo real, detecta el hueco y recupera ese evento
mediante /resume de Agno 3.1.8. Finaliza con contenido completo y una sola llamada al modelo.
Las pruebas de parser, fragmentación UTF-8/TCP y desconexión previas siguen aprobadas.

## Reinicio físico adicional

Fuera de la suite se ejecutó otra integración con procesos Uvicorn temporales, TLS de prueba,
Agno 3.1.8 y SlowModel controlado. Se cerró el lector público y se mató únicamente el proceso
BFF creado para la prueba. El productor privado siguió activo. Tras reiniciar el BFF con las
mismas bases TEMPORALES se llamó a recover y se reprodujo SSE desde el cursor público 3:

```json
{"backend_process_killed_and_restarted":true,"state":"completed","verified":true,"events_complete":true,"model_invocations":1,"resume_after":3,"replayed_events":104}
```

Registro: /private/tmp/finanzas-4r-process-restart.json. Todos los procesos temporales creados
se terminaron al salir. No se interrumpieron procesos reales ni se cambiaron sus puertos.

## Retención y carga

Política completa y variables de entorno: PHASE4R.md.

- TTL: siete días desde cierre; solo terminales completos, sin leases activos.
- Worker: intento cada 60 s, hasta 100 journals por ciclo; CLI manual con dry-run y --apply.
- Reordenación: 32 eventos/131072 bytes por run; timeout de hueco 2 s por intento.
- Por run: 2048 eventos/1000000 bytes; presupuesto nativo 2000/500000; contenido 65536 bytes.
- Global: 64 MiB de payload técnico; umbral de admisión de 256 MiB de páginas SQLite usadas.
- Reserva de 1000000 bytes por run no resuelto. Capacidad insuficiente: 507 para trabajo nuevo.
- Journal expirado: 410; GET run sigue ofreciendo el resultado final autorizado.
- No se eliminan conversaciones, usuarios, resultados financieros ni registros de Agno.

Carga sintética: 250 eventos de 128 caracteres; contenido final acumulado 32000 bytes,
payload persistido 39285 bytes, incremento máximo medido con tracemalloc 141650 bytes
(límite de regresión 8 MiB). Es una carga acotada del camino backend, no un benchmark de
capacidad máxima ni una medición de todos los buffers internos de Agno.

## Archivos

Modificados:

- apps/backend/auth.py: Settings, esquema 5 y configuración de entorno.
- apps/backend/run_service.py: cierre transaccional, reparación, buffer, timeout y mantenimiento.
- apps/backend/run_routes.py: campos públicos, recuperación terminal, leases, 410/503 y liberación SSE.
- scripts/start_finanzas.py: exige esquema 5.
- apps/backend/PHASE4.md: referencia a las garantías y operación de Fase 4R.

Creados:

- apps/backend/run_journal.py: transacciones del journal, cierre, reparación y retención.
- scripts/migrate_phase4r.py: respaldo consistente y migración explícita.
- scripts/cleanup_run_journal.py: limpieza local; simulación por defecto, respaldo antes de --apply.
- apps/backend/tests/test_phase4r.py: 36 casos de regresión.
- apps/backend/tests/test_phase4r_tcp.py: tres integraciones TCP reales.
- apps/backend/PHASE4R.md: contrato, política, operación y límites.
- apps/backend/PHASE4R_RESULTS.md: este informe.

## Conservación y condiciones pendientes

Los quince archivos protegidos conservan sus hashes frente a
backups/phase2-20261029T164925554756Z/manifest.json, incluidos agentos.py, sesiones.db,
WAL/SHM y ChromaDB. La captura consistente de Fase 4 contiene siete historiales y los siete
mantienen user_id=NULL; los archivos de origen siguen coincidiendo con esa captura.
app.db real conserva exactamente el hash anterior a esta remediación, esquema 4 y cero
usuarios, sesiones de autenticación, conversaciones nuevas, runs o eventos de prueba.
Gemini y funciones financieras no se tocaron. No hay migración de propietarios.

Antes del próximo arranque se necesita migrar al esquema 5 con el script respaldado; no se
aplicó durante este trabajo. Persisten las reservas de Fase 2: HTTPS real con navegador,
atomicidad del registro y enumeración de correos. El TLS temporal de pruebas no cierra
la reserva de un navegador/producto real.

No se garantiza recuperar eventos que Agno ya descartó, reiniciar un productor tras caída
de AgentOS ni detener un proveedor no cooperativo. Journals contradictorios se bloquean
para conciliación manual, sin renumerar eventos. La limpieza reutiliza páginas y no compacta
archivos; los umbrales son de admisión, no una cuota física global. Otros datos persistentes
conservados requieren monitorización. Operación soportada: un worker por servicio y disco
local compartido para SQLite/locks. El buffer interno de Agno sigue teniendo sus límites
propios por cantidad de eventos. Fase 4R se entrega para auditoría; Fase 5 no está autorizada.
