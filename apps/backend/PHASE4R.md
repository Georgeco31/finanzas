> **Registro histórico.** El estado de cierre y las instrucciones vigentes están en [README](../../README.md) y `docs/CIERRE_GITHUB.md`. Los estados «servicios iniciados» y resultados de esta fase corresponden a su fecha.

# Fase 4R — cierre atómico, índices nativos y retención

Alcance: backend local, Agno 3.1.8, sin frontend ni Gemini real en las pruebas.
Esta fase no autoriza Fase 5. Sustituye las garantías de cierre y retención de PHASE4.md.

## Preparación y operación

La base real queda sin migrar durante la implementación. El esquema requerido ahora es 5.
Con los servicios detenidos de forma coordinada, ejecutar desde la raíz:

```sh
.venv/bin/python scripts/migrate_phase4r.py
.venv/bin/python scripts/start_finanzas.py --check
.venv/bin/python scripts/start_finanzas.py
```

La migración ejecuta primero backup_phase2.backup(): captura original, WAL/SHM e índices,
valida hashes y genera copias SQLite consistentes sin abrir las bases protegidas originales.
Añade columnas a message_runs y las tablas run_reorder/run_readers; no modifica Agno ni
asigna propietarios a historiales antiguos. Es idempotente. El arranque rechaza esquema 4;
no se migra silenciosamente. TLS/clave privada y requisitos del launcher de Fase 3R siguen vigentes.
Un worker público y uno privado; almacenamiento SQLite y locks en disco local macOS/Linux.

## Cierre y reparación

BEGIN IMMEDIATE abarca snapshot, único evento completed/failed/cancelled, contenido,
verified, terminal_at, last_seq y estado. Una excepción o caída antes del commit revierte
el conjunto. Los IDs públicos son monotónicos y no se reciclan tras la purga.
El mismo cierre repetido no añade eventos. Un cierre terminal contradictorio se rechaza.
La cancelación local y su cierre comparten la transacción que excluye remote_claimed.

El arranque y el worker reparan cierres antiguos incompletos en lotes acotados. GET events
repara antes de comenzar SSE y POST recover también permite reparar terminales. Un snapshot
existente se reutiliza; un terminal ausente se añade una vez. completed se reconcilia con
Agents API y el contenido visible de Sessions API; para un run histórico puede existir una
respuesta posterior en la sesión. No basta el JSON local. Un fallo de conciliación devuelve
503 genérico al intentar SSE. Un journal contradictorio (por ejemplo terminal existente sin
snapshot, o múltiples terminales) se bloquea para revisión, sin renumerar lo ya entregado.
La purga excluye cierres incompletos. No se ocultan corrupciones como si fueran expiraciones.

## Índices, recuperación y garantías

native_index es el último índice NATIVO contiguo confirmado. last_seq/event_id/id son
identificadores del journal PÚBLICO; nunca se envían como cursor a Agno. Índices duplicados
ya confirmados no añaden deltas. Eventos futuros se guardan filtrados, nunca crudos, en
run_reorder (por defecto 32 entradas y 131072 bytes por run). El evento que rellena el hueco
se procesa directamente, incluso si ese buffer está lleno. Al cerrar un hueco se drena
el prefijo contiguo en la misma transacción que actualiza el cursor y el contenido.
El buffer persiste a través de reinicios del backend. No contiene argumentos/resultados
privados, nombres crudos de herramientas ni trazas.

Un hueco tiene un plazo de 2 segundos por intento. EOF con huecos, timeout o desbordamiento
genera native_event_gap, estado uncertain y recuperación del mismo run mediante /resume
con last_event_index NATIVO contiguo. Nunca se reenvía message. El worker reintenta y, después
de tres intentos fallidos, deja unrecoverable, salvo que pueda conciliar un resultado final.
El plazo general de ejecución prevalece sobre los reintentos. El exceso del buffer es explícito:
no se avanza el cursor ni se inventa contenido; se intenta recuperar desde el prefijo durable.

Agno mantiene su buffer en memoria: /resume puede recuperar lo todavía retenido, pero no
recupera índices ya eliminados ni productores muertos tras reiniciar AgentOS. Si se perdió
un evento intermedio y el resultado final completo coincide con Sessions API, snapshot
reemplaza el contenido parcial y permite completed/verified=true, con events_complete=false.
Si no existe esa evidencia, no se verifica el contenido ni se inventa el resultado.
Incluso sin hueco observado, recuperar solo el resultado final sin haber observado un terminal
nativo contiguo deja events_complete=false. verified verifica el resultado/estado, no promete
integridad de todos los eventos. Estos campos aparecen en JSON y events_complete en snapshot.

Garantías: contenido final autorizado y conciliado cuando completed/verified; integridad y
orden de eventos proyectados solo cuando events_complete=true. El journal es una proyección
filtrada, no un archivo de todos los datos nativos de Agno. Un terminal nativo recibido por
adelantado permanece en el buffer hasta cerrar el hueco o conciliar explícitamente el resultado.

## Retención y capacidad

Valores predeterminados configurables mediante Settings y, en el launcher productivo, entorno:

| Variable | Valor |
|---|---:|
| FINANZAS_JOURNAL_RETENTION_SECONDS | 604800 (7 días desde terminal_at) |
| FINANZAS_JOURNAL_MAX_BYTES | 67108864 (64 MiB de payloads técnicos) |
| FINANZAS_DATABASE_MAX_BYTES | 268435456 (256 MiB de páginas SQLite utilizadas, umbral de admisión) |
| FINANZAS_RUN_SECONDS | 120 |
| FINANZAS_GAP_SECONDS | 2 |

Límites por run: 2000 eventos nativos proyectados/500000 bytes; journal total 2048 eventos/
1000000 bytes; contenido visible 65536 bytes. Se reserva capacidad de un millón de bytes
por run no resuelto al admitir otro mensaje. Si el presupuesto global o el umbral de base
no permite esa reserva, POST devuelve 507; repetir una clave existente sigue siendo posible.
No se eliminan datos jóvenes ni runs activos para hacer sitio. La cuota de payload se verifica
además dentro de cada escritura serializada.

Con el worker habilitado, la limpieza se intenta cada 60 segundos, máximo 100 journals por
ciclo. Solo elimina eventos técnicos y buffers de runs terminales completos, vencidos y sin
lectores. Conserva message_runs, contenido final, identificadores, propiedad, last_seq,
usuarios, conversaciones, Sessions API y datos financieros. Marca journal_expired=true.
GET events devuelve 410 aunque el cursor fuese correcto antes; GET run conserva el resultado
final autorizado. El primer cursor no se recicla y un reintento idempotente no ejecuta otra vez.

Cada lector adquiere un lease SQLite de 130 segundos antes de abrir SSE (conexión máxima de
125 segundos). Se elimina al cerrar; si el proceso cae expira. BEGIN IMMEDIATE serializa
admisión de lectores, escritura, finalización y purga entre procesos. La purga nunca retira
parcialmente un journal. Los locks de ejecución y las limitaciones a un worker siguen vigentes.

Limpieza manual local (sin endpoint administrativo público):

```sh
.venv/bin/python scripts/cleanup_run_journal.py
.venv/bin/python scripts/cleanup_run_journal.py --apply
```

El primer comando solo informa elegibilidad; --apply realiza respaldo consistente antes de
mutar. Puede cambiarse el plazo con --retention-seconds; usar la misma política que el servicio.
Si hay escritores durante el respaldo, este puede rechazar la captura: coordinar mantenimiento.
No se ejecutaron estos comandos contra la base real durante la remediación.

La purga libera páginas reutilizables; no compacta el archivo ni ejecuta VACUUM. El umbral
SQLite es de admisión, no una cuota física del sistema de archivos: incluye reservas para
trabajo aceptado, pero otras escrituras de autenticación/conversaciones siguen sus políticas.
El archivo y resultados finales retenidos requieren monitorización y mantenimiento. Al
agotarse capacidad se rechaza trabajo nuevo; no se borran resultados financieros para continuar.

## Cancelación, pruebas y reservas

Cerrar SSE solo cierra el lector. Vencer el plazo limita el colector y solicita cancelación;
la API remota puede cancelar su tarea sin detener un thread/proveedor subyacente. verified
cancelled confirma el ciclo de vida informado por Agno, no la preempción de toda operación
externa. Un proveedor no cooperativo puede seguir trabajando; la prueba usa un thread
controlado que continúa después de cancelar su waiter. No se afirma detención forzosa.

```sh
PYTHONDONTWRITEBYTECODE=1 RUN_LOCAL_HTTP_TESTS=1 .venv/bin/python -B -m pytest apps/backend/tests -q -ra -p no:cacheprovider
```

La suite conserva las pruebas previas y añade fallos transaccionales, caída real de procesos,
reparación legacy con Sessions API, dos finalizadores, índices desordenados/duplicados,
resume real de Agno, vencimiento remoto simulado, dos lectores TCP TLS simultáneos, leases
contra purga, timeout de proveedor no cooperativo y carga sintética acotada con tracemalloc.
La carga sintética verifica el camino del backend, no sustituye una prueba de capacidad del
proveedor o de los buffers internos de Agno. Agno limita su buffer por número de eventos,
no mediante esta cuota local de bytes. No se ejecuta Gemini ni conocimiento real.

Siguen pendientes HTTPS real con navegador, atomicidad de registro y política de enumeración
de correos (Fase 2). No hay recuperación garantizada de productores tras caída de AgentOS,
preempción de proveedores externos ni operación con múltiples workers. No se autoriza Fase 5.
