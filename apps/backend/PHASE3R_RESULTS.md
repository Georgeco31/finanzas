> **Registro histórico.** El estado de cierre y las instrucciones vigentes están en [README](../../README.md) y `docs/CIERRE_GITHUB.md`. Los estados «servicios iniciados» y resultados de esta fase corresponden a su fecha.

# Fase 3R — Entrega para nueva auditoría

Fecha: 29 de octubre de 2026. Alcance: corregir exclusivamente A-D, regresiones y conservación.
Estado: correcciones implementadas; detenido antes de Fase 4. Guía única: [PHASE3R.md](PHASE3R.md).

## 1. Hallazgos corregidos y evidencia

| Hallazgo | Corrección | Evidencia |
|---|---|---|
| Alternativa sin autenticación | Proceso antiguo retirado; launcher único con arranque verificado y sin fallback | Conexión TCP rechazada en IPv4/IPv6 en 7777, 7778 y 8443 al finalizar; pruebas de guard y puertos ocupados |
| Receptor acepta JWT sin exp | Política estricta antes del middleware de Agno | Todas las ausencias/valores vacíos se rechazan; firma/algoritmo/issuer/audience/expiración y permisos probados |
| Creación incierta y reintentos | Clave persistente por usuario/solicitud/UUID, estados explícitos y conciliación GET-only | Respuesta perdida tras commit se recupera sin repetir POST; reintentos simultáneos producen una sola sesión |
| Carrera renombrado/eliminación | Locks por sesión entre procesos y fence compartido con el receptor | DELETE espera el renombrado; solicitudes tardías se rechazan; doble DELETE devuelve 204 sin borrar remoto |

El proceso antiguo PID 98144 fue inspeccionado: Python del proyecto, padre shell, sin
conexiones TCP establecidas. Se informó del impacto antes de interrumpirlo. Tras respaldo
y verificación se usó SIGSTOP, se revalidaron hashes y se usó SIGKILL para evitar el cierre
SQLite/checkpoint y conservar exactamente WAL/SHM. No se retiró otro proceso ni se reinició
ningún servicio permanente. El cliente anterior dejó de tener servicio en 7777.

El nuevo procedimiento reutiliza 127.0.0.1:7777 exclusivamente para AgentOS protegido y
mantiene el BFF en 8443. No usa frontend viejo, no migra automáticamente, no termina procesos
ajenos y rechaza un listener preexistente antes de crear hijos. El BFF productivo comprueba
la política remota antes de inicializar persistencia. El launcher supervisa a ambos hijos.

## 2. Archivos creados

- `apps/backend/jwt_policy.py`: requisitos y validación estricta del receptor JWT.
- `apps/backend/operation_lock.py`: locks flock con espera acotada, compartidos entre procesos.
- `apps/backend/creation_service.py`: idempotencia durable y conciliación acotada GET-only.
- `apps/backend/startup.py`: guardas de arranque y sondas de seguridad remotas.
- `apps/backend/tests/test_phase3r.py`: 59 regresiones nuevas.
- `scripts/start_finanzas.py`: único launcher soportado de los dos procesos locales.
- `scripts/migrate_phase3r.py`: respaldo seguido de migración explícita del esquema 2 al 3.
- `scripts/reconcile_creations.py`: conciliación manual autorizada desde el ledger, sin user_id arbitrario.
- `apps/backend/PHASE3R.md` y `PHASE3R_RESULTS.md`: guía vigente e informe.

## Archivos modificados

- `apps/backend/private_agentos.py`: JWT estricto, fence y comprobación de tombstone antes
  de renombrar, factory restringido al procedimiento seguro.
- `apps/backend/agentos_client.py`: contrato security_revision=3r1, preflight NotSent,
  origen local 7777 y límite total de 15 segundos por petición remota.
- `apps/backend/conversations.py`: clave de idempotencia obligatoria, estado/conciliación
  por operación, locks por sesión y eliminación repetible, local y no destructiva.
- `apps/backend/auth.py`: esquema 3, worker de conciliación, guard productivo antes de
  persistencia y respuesta 409 para locks ocupados. Autenticación anterior conservada.
- `apps/backend/tests/test_conversations.py`: 44 casos conservados, adaptados al nuevo
  contrato, clave obligatoria y fence del receptor. Los 29 casos de test_auth.py se conservan.
- `scripts/backup_phase2.py`: SQLite abre una copia privada del snapshot, no los originales
  protegidos. Esto evita limpieza accidental de WAL/SHM tras retirar el último proceso.
- `.gitignore`: exclusión de los archivos de locks operativos.
- `apps/backend/README.md`, `PHASE3.md`: guía vigente y señalización del procedimiento antiguo
  como histórico, no soportado para arranque.
- `app.db`: esquema 3, ledger ampliado, archivo de ledger v2 e idempotencia; filas anteriores
  conservadas. No se modificó ninguna tabla interna de Agno para implementar propiedad.

No se editaron agentos.py, frontend, conocimientos, Gemini, ChromaDB ni herramientas.
No se instalaron dependencias nuevas durante 3R. No hubo commit, push ni despliegue.

## 3. Pruebas ejecutadas y resultados

Última ejecución de código, incluida la regresión del respaldo y el fence ante timeout:

```text
RUN_LOCAL_HTTP_TESTS=1 .venv/bin/python -m pytest apps/backend/tests -xq
132 passed in 25.30s
```

Inventario contrastado con AST: test_auth.py=29; test_conversations.py=44; test_phase3r.py=59.
Se mantienen los 73 escenarios previos. La variable habilita el servidor TCP temporal;
se cierra al terminar. Todas las escrituras de pruebas usan SQLite temporal. No se llama
al modelo Gemini ni a herramientas financieras. No se midió cobertura de líneas ni carga.

## 4. JWT negativo

- 8 claims omitidos, individualmente: exp/sub/aud/iss/scopes/iat/nbf/jti → 401.
- Los mismos 8 claims vacíos → 401.
- 10 tipos/valores inválidos, incluidos exp booleano, audiencia como lista y scopes de tipo
  incorrecto → 401.
- 5 scopes excesivos: admin, comodín, delete, ejecución y admin desconocido → 403.
- 6 casos de firma/algoritmo/tiempo: clave incorrecta, HS384, none, firma manipulada,
  duración excesiva y fechas futuras → 401.
- Permiso de lectura sin escritura: POST /sessions → 403; sin permiso de agente → 403;
  petición anónima protegida → 401.
- Los casos anteriores de aud/iss incorrectos y token vencido también pasan.

Son 37 regresiones negativas dedicadas, más el caso de permisos que comprueba tres
operaciones. La validación exterior es obligatoria y precede al middleware nativo de
Agno 3.1.8, cuya autorización y user_isolation siguen habilitados.

## 5. Idempotencia, conciliación y concurrencia

- Misma clave + usuario + cuerpo → un UUID; primera respuesta 201, replay 200.
- Misma clave con otro cuerpo → 409. La misma clave en otro usuario tiene ámbito separado.
- Cuatro solicitudes simultáneas idénticas → 201/200/200/200, un POST remoto y una fila.
- Fallo previo al POST conocido → failed/sent=0; retry conserva UUID y solo hace un POST efectivo.
- Fallo incierto anterior al commit → nunca se reenvía POST, aunque el GET responda 404.
- Commit remoto y excepción antes de recibir respuesta → GET recupera el UUID original.
- Respuesta perdida y primera conciliación indisponible → 503 y posterior replay 200, sin duplicado.
- Fallo de reserva local → rollback del ledger y operación; cero llamadas remotas.
- Fallo de activación local y worker caído → reserva durable pending; un servicio nuevo o
  el worker la recupera mediante GET, sin un segundo POST.
- Conciliación no resuelta → uncertain/manual_review al alcanzar umbral; no acumula pending
  ni continúa reintentos automáticos indefinidamente. La revisión manual tampoco emite POST.
- Estado/conciliación de operación ajena → 404; conciliación sin CSRF → 403.
- Carrera de auditoría: renombrado bloqueado, DELETE espera; termina PATCH 200 antes de DELETE
  204. La modificación ocurre con estado active, nunca después del tombstone.
- Operación remota simulada tras timeout: DELETE espera el fence aun sin lock del BFF.
  Tras eliminar, un POST real al receptor para renombrar devuelve 404 y el nombre no cambia.
- DELETE repetido, concurrente o con transporte remoto indisponible → 204 para el dueño;
  sesión ajena → 404. La fila remota sigue existiendo.
- Replay de clave eliminada → 410. Lectura/renombrado posteriores → 404.
- Otro proceso intenta tomar un flock retenido → busy; al liberarlo obtiene el lock.
- Respaldo WAL/SHM: las conexiones SQLite se impiden sobre originales y la copia consistente
  preserva siete historiales y hashes. Prueba dedicada aprobada.

La prueba HTTP real usa Agno 3.1.8 con bases temporales. La simulación de timeout/fence es
controlada; no se provocó una interrupción de escritura financiera ni un fallo de red real
contra las bases del usuario.

## 6. Conservación y estado operativo final

Respaldo inicial 3R: `backups/phase2-20261029T181119853239Z/`.
Respaldo previo al esquema 3: `backups/phase2-20261029T182945103326Z/`.

- 15/15 archivos protegidos coinciden con el manifiesto inicial de Fase 2, incluidos todos
  los WAL/SHM y archivos Chroma. Comprobado después de retirar el proceso y migrar app.db.
- Los siete historiales mantienen los mismos IDs y propietarios NULL; no hay migración.
- Snapshots SQLite verificados, app.db integrity_check=ok y foreign_key_check sin violaciones.
- Users/sessions/rate_limits reales coinciden con el respaldo previo a migración.
- Conteos reales: usuarios 0, sesiones 0, conversation_links 0, creation_operations 0,
  conversation_links_v2_archive 0. Sin datos permanentes de prueba.
- Conexiones directas a IPv4 e IPv6 en 7777/7778/8443 → ECONNREFUSED. Ningún servicio permanente
  quedó activo ni hay alternativa antigua atendiendo solicitudes.
- `scripts/start_finanzas.py --check` falla de forma segura por ausencia de la clave privada
  0600. No se generaron credenciales/certificados reales para ocultar ese requisito.

## 7. Riesgos y límites restantes

- Pendientes de Fase 2 conservados: HTTPS real del BFF/navegador, atomicidad del registro y
  política de enumeración de emails. No se presentan como resueltos por pruebas HTTP internas.
- Configurar clave/certificado/GOOGLE_API_KEY y usar únicamente el launcher después de la auditoría.
  Reutilizar el agente original al iniciar incluye su preparación de conocimientos existente.
- No hay transacción distribuida ni prueba definitiva de ausencia después de un timeout;
  una operación incierta puede necesitar revisión manual, con datos preservados.
- Los locks/fences exigen ambos procesos en la misma máquina y directorio de app.db sobre
  filesystem local. No se soportan Windows, NFS ni despliegue distribuido.
- No se impide que el propietario del equipo ejecute deliberadamente el archivo legacy
  preservado fuera del procedimiento. No existe fallback de la aplicación hacia ese archivo,
  el proceso anterior se retiró y el launcher rechaza coexistencia en puertos reservados.
- No se implementó retención/purga, recuperación/MFA ni pruebas de carga. El listado mantiene
  lecturas remotas por conversación; la clave de idempotencia debe conservarla el cliente.

Detenido para nueva auditoría. Fase 4, frontend y streaming siguen sin autorización.
