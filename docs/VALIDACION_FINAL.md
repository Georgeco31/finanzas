> **Registro histórico.** El estado de cierre y las instrucciones vigentes están en [README](../README.md) y `docs/CIERRE_GITHUB.md`. Los estados «servicios iniciados» y resultados de esta fase corresponden a su fecha.

# Finanzas AI v2.0 — validación del 9 de diciembre de 2026

## Restauración HTTPS

Se retiró el modo HTTP público de FastAPI, del lanzador, del servidor Next y del BFF. Las cookies conservan `__Host-finanzas_session`, Secure, HttpOnly y SameSite=Strict; se mantienen CSRF y verificación de Origin. El antiguo interruptor FINANZAS_LOCAL_HTTP=1 es rechazado por los lanzadores. La comunicación privada protegida con JWT entre FastAPI y AgentOS permanece en HTTP loopback: no es el acceso público del navegador.

Se generó `.local-tls/ca.pem` y una hoja TLS para localhost/127.0.0.1/::1, válida 90 días. Las claves son 0600. No se instaló confianza en macOS, conforme a la decisión del usuario. El frontend valida el certificado backend con CA explícita y `rejectUnauthorized:true`. Firefox utiliza un perfil exclusivo; no se omiten errores TLS.

Se conserva la clave de firma `.runtime/agentos-signing.key`. El agente mantiene Gemini, herramientas DuckDuckGo/Website/Calculator, SQLite y ChromaDB. Se retiró la inserción automática de documentos al importar `agentos.py`: la indexación puede consumir embeddings y ahora exige ejecución explícita separada; el lanzador rechaza FINANZAS_INDEX_KNOWLEDGE=1. Consultar conocimiento existente puede consumir embeddings al formular una pregunta y requiere autorización para pruebas reales.

## Preservación y migración

Respaldos verificables: `backups/phase2-20261209T223649197342Z` y `backups/phase2-20261209T223741101239Z`, con raw, snapshots consistentes SQLite y manifiestos SHA-256. Rutas efectivas ancladas a la raíz del proyecto, no al directorio de invocación.

`app.db` pasó de esquema 4 a 5 mediante `scripts/migrate_phase4r.py`; migración aditiva y datos existentes conservados. Antes y después hay 0 usuarios, 0 sesiones de autenticación, 0 conversaciones vinculadas y 0 ejecuciones. Integridad SQLite: ok. No se crearon cuentas de demostración permanentes.

`sesiones.db` contiene 7 sesiones históricas sin usuario asignado. Se conservan DB, WAL y SHM idénticos; esas sesiones no se adjudican a usuarios nuevos ni se muestran cruzando el aislamiento. Los 14 archivos de sesiones y bases vectoriales comparados conservan sus hashes. Los seis documentos de knowledge están presentes. Evidencia: `artifacts/final-validation/preservation.json`.

## Arquitectura y contraste con el informe

| Afirmación aportada | Evidencia y límites |
|---|---|
| HTTPS local | Servidor Next HTTPS y FastAPI TLS; fixture integral comprobada |
| FastAPI + Next/React/TypeScript/Tailwind | apps/backend y apps/web; agent-ui es un cliente anterior, no el frontend actual |
| Autenticación segura | Argon2id, cookies protegidas, CSRF, JWT interno, pruebas de rechazo e aislamiento |
| Conversaciones persistentes | app.db y sesiones.db; historial heredado sin propietario permanece inaccesible a cuentas nuevas |
| Agno / AgentOS | Agno 3.1.8 real en pruebas con modelo controlado y perímetro JWT |
| Gemini | gemini-3.5-flash-lite y gemini-embedding-001 confirmados disponibles mediante catálogo autenticado; generación no autorizada |
| ChromaDB | finanzas_metodologia_v1, 6 registros, 1536 dimensiones; consulta vectorial local sobre copia aprobada |
| Herramientas financieras | DuckDuckGoTools, WebsiteTools, CalculatorTools conservadas; herramientas externas reales no invocadas |
| SSE | Streaming, herramientas, reconexión, recuperación, cancelación e historial verificados con proveedor controlado |
| Monochrome Dark | Interfaz original conservada; E2E y ocho auditorías axe ejecutadas |

No se encontró el Word de Práctica 2 dentro del proyecto. Esta comparación cubre exclusivamente las afirmaciones transcritas en la solicitud; no certifica concordancia literal al 100 % con un documento no disponible. Las pruebas controladas no demuestran calidad de respuestas Gemini ni cuota disponible. Catálogo disponible tampoco prueba una generación exitosa.

## Arranque financiero real

Desde `/Users/georgemac/agente-financiero`, configurar de forma privada `.env` con GOOGLE_API_KEY y permisos 0600, o exportarla en la misma terminal. El lanzador carga `.env` sin imprimir secretos; el entorno de la terminal prevalece. No pegar la clave en chats ni comandos que queden en historial.

Terminal 1:

```sh
cd /Users/georgemac/agente-financiero
.venv/bin/python scripts/start_finanzas.py --check
.venv/bin/python scripts/start_finanzas.py
```

Terminal 2:

```sh
cd /Users/georgemac/agente-financiero
npm --prefix apps/web run build
npm --prefix apps/web start
```

Terminal 3 (Firefox oficial Playwright y NSS certutil ya presentes):

```sh
cd /Users/georgemac/agente-financiero
node scripts/open_local_browser.mjs
```

Frontend: https://localhost:3000. FastAPI: https://localhost:8443. AgentOS privado: 127.0.0.1:7777, no abrirlo como interfaz. Todos los servicios de la aplicación se enlazan a 127.0.0.1. Otro navegador sin la CA confiable rechazará el certificado: usar el perfil aislado, según la preferencia expresada, sin desactivar validación.

Detener con Ctrl+C en la terminal del frontend y en la del lanzador backend; este último detiene solo sus hijos. Cerrar Firefox o Ctrl+C en su terminal. No usar killall ni detener procesos ajenos.

## Demostración sin consumo de Gemini

```sh
.venv/bin/python -B scripts/run_phase5_fixture.py
```

Esta fixture usa bases y CA desechables; no representa respuestas Gemini. Las pruebas E2E configuran automáticamente confianza en un perfil efímero. No ejecutar integración y E2E simultáneamente sobre la misma fixture: ambos utilizan su contador global de invocaciones.

## Capturas académicas recomendadas

1. Login y registro con la URL HTTPS visible.
2. Chat vacío, sidebar y creación de conversación.
3. Respuesta progresiva y evento de herramienta.
4. Respuesta con Markdown, tabla, fórmula y código.
5. Selección, renombrado y reapertura del historial tras recargar.
6. Segunda cuenta sin acceso a conversaciones de la primera.
7. Cancelación solicitada y confirmada; recuperación tras desconexión.
8. Cierre de sesión y redirección a login.
9. Terminales con listeners localhost y resúmenes de pruebas, sin secretos.
10. Consulta local de ChromaDB y sus seis documentos.

Las capturas de la fixture deben rotularse «modelo controlado, sin Gemini». Capturas de respuestas reales requieren autorización específica para consumo de generación y embeddings. No mostrar .env, claves privadas ni cookies/tokens en las capturas.

## Resultados actuales ejecutados

| Verificación | Resultado |
|---|---|
| Backend completo, incluidas pruebas TCP | 228 passed, 0 skipped, 1 advertencia de formato JUnit; 64,32 s |
| Frontend unitario | 16 passed, 0 fallos |
| Integración HTTPS | 8 passed, 0 fallos; 21,95 s |
| E2E Firefox | 3 passed, 0 fallos; 42,8 s |
| Accesibilidad axe | 8 auditorías, 0 infracciones; 3 reportes con comprobación manual aria-hidden-focus |
| ESLint / TypeScript / build | Aprobados |
| Certificado local | openssl verify y hostname localhost aprobados; expira 9 de marzo de 2027 |
| ChromaDB | Consulta por vector existente en copia aprobada; sin embeddings nuevos |

La suite backend anterior declarada de 222 casos sigue cubierta; el resultado actual es 228 por las seis regresiones que rechazan HTTP. Se reemplazaron las pruebas del modo HTTP eliminado por pruebas de rechazo, sin cambiar las suites originales de autenticación/SSE para ocultar errores.

Intentos previos: la ejecución backend bajo sandbox produjo 222 aprobados y 6 fallos de permiso al abrir sockets; se repitió con permisos de loopback y pasó completa. Una ejecución concurrente de integración y E2E produjo un fallo del contador global de invocaciones de la fixture (2 frente a 1); repetida secuencialmente, integración pasó completa. Los resultados aprobados corresponden a ejecuciones reales; Gemini y embeddings reales no se ejecutaron. La advertencia pytest trata `record_property` con JUnit xunit2 y no afecta las aserciones.

Evidencias vigentes en `artifacts/final-validation/`: backend-final.txt/xml, frontend-tests.txt, frontend-build.txt, frontend-lint.txt, frontend-typecheck.txt, integration.txt, e2e.txt, accessibility-summary.json y reportes axe, chroma-check.json, preservation.json. `backend-tests.txt` conserva el intento restringido y no es el resultado final.


## Cierre del arranque real

GOOGLE_API_KEY se cargó desde `.env` (0600) y llegó al subproceso del agente mediante el entorno del lanzador. La consulta autenticada de catálogo confirmó **gemini-3.5-flash-lite AVAILABLE** y **gemini-embedding-001 AVAILABLE**. No hubo generación ni embeddings reales; la cuota efectiva para esas operaciones sigue sin comprobarse.

AgentOS inició en 127.0.0.1:7777 y FastAPI HTTPS en 127.0.0.1:8443; Next HTTPS en 127.0.0.1:3000. Se verificó con lsof que estos listeners no exponen la aplicación a la red externa. El frontend real mostró un 503 inicial por confiar en la hoja en lugar de la CA; se corrigió el valor por defecto del BFF a `.local-tls/ca.pem`, se recompiló y reinició Next. Luego `/api/auth/me` devolvió 401 tanto directamente como mediante BFF, el resultado correcto sin autenticación. Se repitieron las 16 unitarias, ESLint y TypeScript después de la corrección; la build final pasó.

`scripts/verify_local_browser.mjs` ejecutó una comprobación adicional contra el sistema financiero real en Firefox con confianza aislada y `ignoreHTTPSErrors:false`: login 200, proxy auth/me 401, CSRF 200, cookie Secure/HttpOnly/SameSite Strict y no accesible en document.cookie. No creó usuarios ni envió mensajes. Evidencia en `real-browser-smoke.json`, `real-browser-smoke.txt` y `real-login-desktop.png`. Se abrió además Firefox visible mediante `scripts/open_local_browser.mjs`.

Al arrancar ChromaDB cambió su contador técnico `acquire_write` (9→10); por ello **no se afirma que chroma.sqlite3 siga idéntico byte a byte después del arranque real**. La comparación de todas sus tablas contra el respaldo confirmó idénticos documentos, embeddings, metadatos, colecciones, cola e índices de texto; los archivos del índice vectorial también conservaron sus hashes. Evidencia: `chroma-startup-comparison.json`. Las 7 sesiones históricas DB/WAL/SHM siguen idénticas y la clave de firma no cambió. app.db puede incorporar sesiones anónimas y contadores de límite al navegar; las cuentas académicas deben registrarse desde la interfaz.

Estado de entrega: servicios reales iniciados y navegador aislado abierto. Para detener esta ejecución administrada desde Codex, pedir «detén Finanzas AI»; para ejecuciones propias, Ctrl+C en ambas terminales como se indica arriba. Si cierras el perfil aislado mientras su proceso sigue activo, espera su salida antes de abrirlo de nuevo.

Pendientes explícitos: no se autorizó consumo de generación ni embeddings, por lo que no se ejecutó respuesta financiera real ni consulta semántica que genere un vector nuevo. No se aportó Word para comparación literal. El catálogo confirma identidad y disponibilidad de modelos, no cuota suficiente ni respuesta exitosa. No se certifica accesibilidad integral: axe deja tres comprobaciones manuales que los E2E complementan con controles de foco.
