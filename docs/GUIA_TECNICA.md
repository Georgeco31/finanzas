# Guía técnica de Finanzas AI v2.0

Esta guía y el [README](../README.md) describen la ejecución vigente. Los informes de fases anteriores se conservan como registros de su fecha.

## Componentes

`agentos.py` define el agente `finanzas-ai`: Gemini `gemini-3.5-flash-lite`, respuestas en español, contexto de los últimos cinco runs, conocimiento financiero y herramientas DuckDuckGoTools, WebsiteTools y CalculatorTools. Las herramientas buscan fuentes, leen páginas o calculan; su disponibilidad externa y sus resultados requieren comprobación humana. No se ejecutan consultas externas en las pruebas controladas.

`apps/backend/private_agentos.py` reutiliza el agente con Agno 3.1.8, aislamiento de usuario y JWT HS256 interno de corta duración. El perímetro rechaza acceso desde el navegador, rutas no autorizadas y permisos excesivos. Se ejecuta un solo worker porque la recuperación de Agno utiliza también estado en memoria.

`apps/backend` expone FastAPI por HTTPS y coordina autenticación, conversaciones y ejecuciones. `apps/web` presenta la interfaz Next/React/TypeScript/Tailwind y actúa como BFF: permite únicamente el contrato público de FastAPI y traduce el Origin web al del backend. El navegador nunca recibe la clave interna ni GOOGLE_API_KEY.

## Conocimiento y embeddings

Los seis Markdown de `knowledge/` cubren fundamentos, razones financieras, análisis vertical/horizontal, flujo de caja, evaluación empresarial y metodología/fuentes. `ChromaDb` persiste en `base_vectorial_finanzas_v1`, colección `finanzas_metodologia_v1`, con `GeminiEmbedder` (`gemini-embedding-001`, 1536 dimensiones).

`scripts/index_knowledge.py --allow-embedding-cost` carga `.env`, exige autorización explícita en el comando y respalda la persistencia antes de importar el agente e insertar documentos con `skip_if_exists=True`. Este paso requiere red y puede consumir cuota; no se ejecuta al arrancar ni como parte del cierre. Una consulta semántica nueva también puede requerir un embedding remoto. La consulta por un vector ya existente en una copia permite comprobar almacenamiento sin consumir Google.

## Registro y sesiones

Las contraseñas se almacenan con Argon2id. El navegador recibe una cookie `__Host-finanzas_session`, Secure/HttpOnly/SameSite=Strict; el backend almacena un hash del token y controla duración total e inactividad. Las mutaciones requieren JSON, Origin permitido y token CSRF ligado a sesión. El cierre de sesión revoca la sesión.

Hay dos conceptos de sesión: la sesión de autenticación en `app.db` y la conversación del agente en `sesiones.db`. No son intercambiables. Los tokens JWT del salto privado contienen identidad, audiencia, emisor, expiración y scopes; no son la cookie del navegador.

## Conversaciones

`conversation_links` vincula cada sesión Agno con su propietario y estado. Las operaciones de creación se registran con claves idempotentes para recuperar una respuesta perdida sin crear conversaciones duplicadas. Las lecturas, renombrados, ejecuciones y eliminación lógica comprueban propiedad. Los historiales heredados con user_id NULL permanecen conservados sin atribuirse a cuentas nuevas.

## Streaming SSE

Un POST autenticado crea la ejecución; el frontend abre el stream SSE de eventos públicos. El backend normaliza contenido y herramientas, mantiene un journal SQLite con índices y controla tamaño, orden y retención. El cliente puede recuperar mediante cursor/Last-Event-ID y obtener snapshots o resultado persistido.

Una desconexión solo interrumpe la recepción; no cancela. La cancelación solicita detener al productor y puede quedar `cancelling` hasta que coopere. Un journal expirado devuelve 410 y permite recuperar el resultado final si existe, sin prometer todos los eventos intermedios. Los estados inciertos se muestran y requieren recuperación explícita; no se reenvían automáticamente consultas cuyo envío podría haberse confirmado.

## Persistencia SQLite

| Ruta local excluida de Git | Función |
|---|---|
| `app.db` | Usuarios, sesiones de autenticación, límites, enlaces de conversaciones, operaciones idempotentes, runs y journal |
| `sesiones.db` | Historial de Agno |
| `base_vectorial_finanzas_v1/` | ChromaDB: SQLite e índices vectoriales |
| `backups/` | Copias raw y snapshots SQLite consistentes, con manifiesto de hashes |

Las rutas del agente y del backend se resuelven desde la raíz del código. Los scripts de preparación, indexación y TLS deben ejecutarse desde esa raíz. Los WAL/SHM forman parte de la persistencia local y nunca se deben borrar para «limpiar» el proyecto.

## Migraciones y preservación

Para instalaciones nuevas, `scripts/setup_local.py` usa el inicializador existente de autenticación para crear esquema 5, crea historial vacío y una clave aleatoria con permisos restringidos. Rechaza cualquier persistencia previa; no es una herramienta de recuperación. Si falla parcialmente, inspecciona los archivos creados antes de volver a intentarlo.

Para instalaciones existentes, detén servicios y ejecuta solo la migración que corresponda: esquema 1→2 `migrate_phase3.py`, 2→3 `migrate_phase3r.py`, 3→4 `migrate_phase4.py`, 4→5 `migrate_phase4r.py`. Cada script llama antes a `backup_phase2.backup()`. No ejecutes la secuencia a ciegas: comprueba primero el esquema y conserva el respaldo.

El respaldo copia bytes y sidecars sin abrir los SQLite originales, obtiene snapshots consistentes desde copias y comprueba hashes e integridad. También soporta una instalación nueva cuyo historial aún no tiene tabla agno_sessions. Nunca reemplaza la clave de firma.

## HTTPS local

`prepare_local_tls.py` genera CA y hoja separadas, SAN localhost/127.0.0.1/::1 y claves 0600. Rechaza sobrescritura y no modifica el llavero de macOS. FastAPI escucha 127.0.0.1:8443 y Next 127.0.0.1:3000. Next comprueba el backend con `.local-tls/ca.pem` y verificación de hostname activa.

El navegador aislado importa únicamente esa CA en `.runtime/firefox-local`. Los E2E usan otro perfil temporal y la CA desechable de su fixture. No se usan opciones para omitir validación TLS. El salto AgentOS privado permanece HTTP numérico loopback, protegido con JWT; no se publica como API del navegador.

## Ejecución y pruebas

Los comandos completos están en el README. `start_finanzas.py --check` valida certificados, clave, esquema, clave Google, puertos y configuración antes de iniciar. El arranque real comprueba el contrato y las negativas de permisos AgentOS antes de abrir FastAPI. Nunca se utiliza `agentos.py` directamente como servidor público.

Backend: pytest con bases y modelos temporales; frontend: unitarias Node, ESLint, TypeScript y build; integración: HTTPS Next→FastAPI→Agno; E2E: Firefox, SSE, herramientas controladas, Markdown, aislamiento y ocho auditorías axe. La fixture nunca importa el agente financiero real ni sus bases. No ejecutar E2E e integración simultáneamente sobre la misma fixture.

La consulta de catálogo Google es un control externo opcional, separado de la generación. Las pruebas controladas no certifican cuota, disponibilidad de herramientas externas o calidad de respuestas reales.
