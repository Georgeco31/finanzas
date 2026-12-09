> **Registro histórico.** El estado de cierre y las instrucciones vigentes están en [README](../../README.md) y `docs/CIERRE_GITHUB.md`. Los estados «servicios iniciados» y resultados de esta fase corresponden a su fecha.

# Entrega de Fase 2 — 29 de octubre de 2026

Estado: backend de autenticación implementado y probado. Fase 3 pendiente de aprobación.

## Archivos añadidos

- `apps/backend/auth.py`: aplicación independiente, esquema SQLite, Argon2id, sesiones,
  CSRF, validación, expiración, límites persistentes y encabezados de seguridad.
- `apps/backend/main.py`: entrada ASGI sin importar AgentOS.
- `apps/backend/requirements.txt` y `requirements-dev.txt`: dependencias versionadas.
- `apps/backend/tests/test_auth.py`: 29 casos automatizados.
- `apps/backend/README.md`: contrato HTTP, comandos HTTPS, respaldo/restauración y riesgos.
- `apps/backend/PHASE2_RESULTS.md`: este informe.
- `scripts/backup_phase2.py`: snapshots SQLite consistentes y copia verificada de Chroma/WAL/SHM.
- `scripts/smoke_auth.py`: prueba manual opcional contra servidor HTTPS local.
- `.gitignore`: exclusión de datos privados, respaldos, certificados y entorno.
- `app.db`: base nueva, esquema 1, permisos 0600, sin usuarios ni sesiones.
- `backups/phase2-20261029T164925554756Z/`: respaldo privado con manifiesto y hashes.

No se editaron archivos preexistentes de código. Se instalaron `argon2-cffi`, `pytest`
y sus dependencias faltantes en `.venv`.

## Verificación ejecutada

```text
.venv/bin/python -m pytest apps/backend/tests -q
29 passed in 1.89s
```

Cobertura de escenarios: registro/login/me/logout, normalización y unicidad de email,
Argon2id y hashes de sesión, atributos de cookies, fijación/manipulación y revocación
de sesión, CSRF ausente/incorrecto/cruzado/obsoleto, origen obligatorio, expiración
absoluta/anónima/por inactividad, renovación de inactividad, límites por IP y email,
persistencia de límites tras reinicio, concurrencia y registro duplicado simultáneo,
validación y ausencia de reflejo de contraseñas, cuerpo fragmentado excesivo, HTTPS,
Host, rutas privadas ausentes, SQL parametrizado y aislamiento de persistencia.

Se verificó `PRAGMA integrity_check = ok` en todos los snapshots SQLite y en la nueva
`app.db`. Esta última contiene 0 usuarios y 0 sesiones. Los 15 hashes SHA-256 de fuentes
protegidas coinciden con el manifiesto: `agentos.py`, `sesiones.db`, sus WAL/SHM y todos
los archivos existentes bajo los tres directorios `base_vectorial*`.

Las 7 conversaciones encontradas mantienen exactamente sus valores previos de
`user_id`, todos sin asignación. No se migró ninguna de las cinco mencionadas ni las
dos adicionales observadas. Las pruebas usan datos temporales y no abren bases legacy.

AgentOS se observó escuchando en `127.0.0.1:7777` y `[::1]:7777`; no se cambió su proceso.
No se expusieron rutas de AgentOS en la nueva aplicación.

## Límites de la validación y pendientes

Las pruebas HTTP se ejecutaron en proceso mediante ASGI, con origen HTTPS y comprobación
de cookies; no se inició un servidor ni se ejecutó `smoke_auth.py` contra TLS real.
El procedimiento manual HTTPS está en README y es el siguiente paso local opcional.
No se desplegaron servicios, no hubo commit/push y no se modificó el frontend.

Antes de uso público quedan: dominio/TLS definitivos y aislamiento de red, política de
registro y verificación de email, recuperación de contraseñas, MFA si se requiere,
observabilidad, pruebas de carga y mantenimiento/custodia de respaldos. El registro
duplicado permite inferir emails existentes; los límites por cuenta pueden ser usados
para bloqueo temporal. Se describen estos riesgos en README.

La decisión sobre propietarios históricos queda explícitamente pendiente. No se
aplicaron Taste Skill, Impeccable ni Emil Kowalski: pertenecen a la fase visual.
