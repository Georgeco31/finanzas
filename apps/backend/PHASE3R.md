> **Registro histórico.** El estado de cierre y las instrucciones vigentes están en [README](../../README.md) y `docs/CIERRE_GITHUB.md`. Los estados «servicios iniciados» y resultados de esta fase corresponden a su fecha.

# Fase 3R — Seguridad y consistencia para desarrollo local

Esta es la única guía vigente de arranque. Sustituye las instrucciones de Fase 2/3.
No hay frontend, ejecución de agentes ni streaming nuevos. Fase 4 sigue pendiente.

## A. Arranque único y retiro de la alternativa

El proceso antiguo PID 98144 de 7777 fue retirado tras comprobar comando, directorio,
parentesco con shell y ausencia de conexiones TCP establecidas. Existía respaldo consistente.
Para conservar exactamente los 15 hashes, se suspendió con SIGSTOP, se revalidaron los
archivos y se finalizó con SIGKILL; no se ejecutó cierre SQLite/checkpoint ni se borraron
WAL/SHM. Los hashes se comprobaron después. No se inició un servicio permanente sustituto.

El procedimiento soportado es `scripts/start_finanzas.py`. Reserva el uso de:

- AgentOS privado: **127.0.0.1:7777**. Reutiliza el puerto anterior con autenticación obligatoria.
- BFF HTTPS: **127.0.0.1:8443**, origen `https://localhost:8443`.
- 7778 debe estar libre; no se admite como origen alternativo.

El launcher rechaza puertos ocupados antes de iniciar procesos; nunca termina servicios
preexistentes. Rechaza orígenes alternativos, credenciales Agno ambientales, claves con
permisos inseguros, TLS ausente/inválido y esquema anterior. Inicia primero el servidor
privado, comprueba contrato, JWT obligatorio, ausencia de exp rechazada, scopes admin
rechazados, permisos de agente y prohibición de navegador. Solo después inicia el BFF,
que repite la verificación antes de abrir app.db. Sin FINANZAS_SAFE_LAUNCH ambos factories
productivos rechazan arranque manual. Si uno de los hijos termina, el launcher detiene
el otro. No hay fallback ni cliente de frontend viejo.

`agentos.py` se conserva byte por byte para reutilizar el agente financiero, no como un
entry point válido. Un propietario del equipo todavía puede ejecutar deliberadamente ese
archivo fuera del procedimiento: el código preservado no es una sandbox del sistema
operativo. La instancia insegura observada fue retirada y el sistema soportado se niega
a coexistir con ella o a conectarse a ella.

## Preparación y ejecución local, después de la auditoría

Desde `/Users/georgemac/agente-financiero`, con la aplicación detenida:

1. Usar `.venv` y dependencias declaradas. Mantener Agno **3.1.8** y las dependencias
   financieras existentes. No se sustituyen Gemini, ChromaDB ni herramientas.
2. `app.db` real ya está en esquema 3. Para una copia en esquema 2, ejecutar explícitamente
   `.venv/bin/python scripts/migrate_phase3r.py`; respalda antes de migrar. No hay migración
   automática al arrancar. Una base nueva de pruebas se inicializa directamente en esquema 3.
3. Crear una clave interna solamente si no existe:

```sh
mkdir -p .runtime .local-tls
chmod 700 .runtime .local-tls
.venv/bin/python -c 'import os,secrets; fd=os.open(".runtime/agentos-signing.key",os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600); os.write(fd,(secrets.token_urlsafe(48)+"\n").encode()); os.close(fd)'
```

No sobrescribir ni imprimir una clave existente. El launcher lee el archivo; no hay que
exportarla al navegador ni utilizar variables NEXT_PUBLIC.

4. Preparar un certificado de desarrollo solo si aún no existe. El siguiente ejemplo
   requiere OpenSSL con `-addext`; nunca sobrescribir certificados existentes sin revisar
   su impacto:

```sh
openssl req -x509 -newkey rsa:2048 -nodes \
  -keyout .local-tls/key.pem -out .local-tls/cert.pem -days 7 \
  -subj '/CN=localhost' -addext 'subjectAltName=DNS:localhost,IP:127.0.0.1'
chmod 600 .local-tls/key.pem
```

Confiar explícitamente en el certificado al usar navegador. No se creó certificado ni
se probó HTTPS real del BFF durante esta corrección: ese pendiente de Fase 2 permanece.

5. Tener GOOGLE_API_KEY en el entorno habitual del agente. Retirar JWT_VERIFICATION_KEY,
   JWT_JWKS_FILE y OS_SECURITY_KEY, así como orígenes personalizados incompatibles.
6. Usar exclusivamente:

```sh
.venv/bin/python scripts/start_finanzas.py --check
.venv/bin/python scripts/start_finanzas.py
```

`--check` es una comprobación previa con servicios detenidos; no inicia procesos ni crea
usuarios. Actualmente falla de forma segura porque no se generaron clave/certificado.
Ctrl+C detiene únicamente los dos hijos del launcher. El arranque privado importa el
agente original y ejecuta su preparación de conocimientos existente (`skip_if_exists`);
no se ejecutó esa importación contra persistencia real durante las pruebas.

## B. Política JWT efectiva

El perímetro ASGI valida antes de llegar al middleware nativo de Agno:

- Firma HS256 con clave interna, sin negociación de algoritmo desde el token.
- Claims obligatorios: exp, sub, aud, iss, scopes, iat, nbf, jti.
- Sub y jti: 32 caracteres hexadecimales; aud/iss exactos y no vacíos.
- Exp/iat/nbf enteros reales (no booleanos); expiración validada sin leeway; nbf=iat;
  duración positiva máxima de 60 segundos y fechas futuras no permitidas para iat/nbf.
- Scopes como lista no vacía, sin duplicados, subconjunto exclusivo de:
  `agents:finanzas-ai:read`, `sessions:read`, `sessions:write`.
- Admin, comodines, run, delete y cualquier permiso desconocido se rechazan con 403.
- Credenciales ausentes/malformadas, PAT, tokens nativos alternativos, claims ausentes,
  algoritmo/firma/tiempo inválidos se rechazan con 401. Los permisos por endpoint siguen
  comprobándose también en el RBAC nativo de Agno, con `user_isolation=True`.

El JWT no sale del backend; no se registran tokens, claves ni cuerpos remotos. Origin,
Fetch Metadata de navegador, IP ajena a loopback, WebSocket y rutas fuera de la lista
permitida siguen rechazados. Cookies, Argon2id, CSRF y límites de Fase 2 se conservan.

## C. Idempotencia y conciliación

`POST /api/agents/finanzas-ai/conversations`, JSON `{name}`, requiere ahora encabezado
**Idempotency-Key: UUID-v4**. El cliente debe generar y conservar una clave por intención
de creación y reutilizarla en todos los reintentos. No es el session_id ni un propietario.
El BFF genera el session_id y guarda en una sola transacción:

- usuario autenticado, agente, hash de clave y huella de la solicitud normalizada;
- nombre solicitado y UUID reservado; estados y planificación de conciliación.

La misma clave/usuario/solicitud devuelve la misma conversación: 201 la primera vez,
200 en replay, con `Idempotency-Replayed`. El replay consulta el estado autorizado actual,
no una copia antigua de la respuesta. Cambiar el cuerpo usando la misma clave produce
409. Cada usuario tiene su propio ámbito de claves. Una clave de una conversación
eliminada devuelve 410 y no vuelve a crearla. Una clave distinta representa una intención
nueva: la idempotencia no intenta adivinar si dos intenciones diferentes eran un duplicado.

| Estado | Significado y recuperación |
|---|---|
| pending | Reserva durable / intento en curso; se marca envío posible antes de entrar al cliente remoto |
| failed | Fallo de preflight comprobado, sin POST; un reintento explícito conserva el mismo UUID |
| uncertain | El POST pudo llegar; repetir hace solo GET de ese UUID, nunca otro POST |
| active | Identidad remota validada; se publica únicamente al propietario |
| deleted | Tombstone local irreversible por la API; permanece en Agno y no se reutiliza su clave |

`AgentOSNotSent` solo se emite si falla el preflight anterior al POST. Un error de red en
el POST, incluso anterior al commit, se trata conservadoramente como incierto. Si el GET
posterior encuentra la sesión con los cuatro identificadores correctos, se activa sin
repetir el POST. Un fallo al activar app.db deja una reserva recuperable por el mismo UUID.
El timeout total por petición remota es 15 segundos, además de los timeouts de conexión/lectura.

El BFF productivo ejecuta conciliación cada 2 segundos, en lotes de hasta 10. Solo hace
GET; las comprobaciones se espacian 5/10/20/40 segundos, hasta 5 intentos o 300 segundos.
Una reserva cuyo proceso murió también entra al conciliador cuando queda libre su lock.
Lo no resuelto pasa a uncertain con `manual_review=true`, sin más intentos automáticos;
no queda pending indefinidamente. No se purgan filas ni se crean sustitutos automáticamente.

Endpoints adicionales, todos autorizados individualmente:

- `GET /api/agents/{agent_id}/creation-operations/{key}`: estado, UUID, checks y revisión.
- `POST /api/agents/{agent_id}/creation-operations/{key}/reconcile`, JSON `{}`: conciliación
  GET-only de la operación propia. Requiere cookie, Origin y CSRF.

Para operaciones marcadas para revisión o reservas previas sin clave conocida, existe
`scripts/reconcile_creations.py --session-id UUID`. El operador carga la clave interna en
AGENTOS_SIGNING_KEY desde el archivo privado; el script obtiene el propietario del ledger,
verifica el servidor seguro y realiza un respaldo consistente antes de cambiar el estado.
No acepta user_id, no emite POST remoto, no adopta sesiones sin vínculo y no asigna dueño a
los siete historiales. Ejecutarlo en reposo; si el respaldo detecta cambios concurrentes,
no se modifica el estado y debe repetirse cuando la persistencia esté estable.

## D. Concurrencia y eliminación

Las operaciones usan `flock` del sistema operativo, por recurso, en `.finanzas-locks/`:

- Creación: usuario/agente/hash de clave. La reserva y el envío se serializan entre workers.
- Lectura/renombrado/eliminación: sesión. La propiedad se vuelve a comprobar dentro del lock.
- Mutación remota: fence compartido entre AgentOS y el BFF, por sesión. DELETE espera una
  operación remota que siga viva aunque el cliente HTTP haya agotado su timeout.

El receptor comprueba además el tombstone/propietario/agente en app.db bajo el fence antes
de permitir un renombrado. Un POST tardío que estaba encolado y llega después del borrado
se rechaza. No basta con verificar otra vez después de modificar la sesión remota.

DELETE actualiza solo el tombstone, no depende de disponibilidad HTTP y no envía DELETE
remoto. Repetirlo sobre la conversación propia devuelve 204, también concurrentemente;
una sesión ajena sigue devolviendo 404. Nuevos PATCH/GET sobre una eliminada devuelven 404.
Si otro proceso retiene un lock más de 5 segundos se responde 409 y Retry-After: 1, sin
completar la operación. Los locks se liberan al cerrar FD o morir el proceso.

## Persistencia y pruebas

Esquema 3: se amplía el ledger de conversaciones con estados failed/uncertain y se añade
creation_operations. La tabla anterior se conserva como conversation_links_v2_archive;
no se elimina ninguna fila ni se modifican tablas internas de Agno. Los pending previos
sin identidad de solicitud se preservan como uncertain/manual_review, sin reenvío posible.

El respaldo usa una copia privada de los bytes capturados para la recuperación SQLite;
**no abre en SQLite los originales protegidos**, evitando cambios de ciclo de vida de
WAL/SHM al haber retirado el último proceso. Se verifican hashes antes/después, contenido
raw y `integrity_check` de los snapshots. Las fuentes deben permanecer estables durante
la captura; si cambian, el respaldo falla y no se migra.

```sh
RUN_LOCAL_HTTP_TESTS=1 .venv/bin/python -m pytest apps/backend/tests -q
```

Las pruebas usan Agno 3.1.8 real y bases temporales; el servidor TCP temporal se cierra al
terminar y no se invoca Gemini. Las regresiones cubren JWT negativo, startup inseguro,
commit perdido, reintentos, rollback local, worker caído, conciliación acotada, carreras,
fences tardíos, doble DELETE y locks entre procesos.

## Límites restantes

- Desarrollo local macOS/Linux y almacenamiento local compartido por ambos procesos.
  `flock` no implementa exclusión distribuida entre máquinas; NFS/Windows no están soportados.
- No hay transacción distribuida ni certeza de ausencia tras un timeout: se mantiene
  incertidumbre explícita y se exige revisión si no puede recuperarse. No hay purga automática.
- El protocolo depende de que el cliente conserve su clave de idempotencia. El frontend
  nuevo aún no existe y el anterior no debe utilizarse.
- Se mantienen pendientes de Fase 2: HTTPS real del BFF/navegador, atomicidad de registro
  y política de enumeración de correos. No se corrigieron recuperación/MFA ni carga.
- Las lecturas concurrentes pueden representar un snapshot anterior a un borrado concurrente;
  no reactivan datos. Las modificaciones están serializadas y el tombstone es duradero.
- No se hicieron commit, push, despliegues ni cambios de frontend. No hay Fase 4 implementada.
