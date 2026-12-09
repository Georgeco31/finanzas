> **Registro histórico.** El estado de cierre y las instrucciones vigentes están en [README](../README.md) y `docs/CIERRE_GITHUB.md`. Los estados «servicios iniciados» y resultados de esta fase corresponden a su fecha.

# Finanzas AI — verificaciones finales de Fase 5

Fecha de revisión: 3 de diciembre de 2026 (America/Guayaquil). Desarrollo local exclusivamente.
La entrega queda para auditoría del usuario; este informe no autoriza el cierre ni la Fase 6.

## 1. Resultado de las verificaciones

| Verificación | Resultado | Evidencia reproducible |
|---|---|---|
| Confianza TLS independiente de Playwright | PASS | `tests/e2e/trusted-test.ts`, `tls.spec.ts`, `artifacts/phase5/tls.json` |
| Rechazo sin CA y con hostname incorrecto | PASS | Segundo escenario Playwright, sin excepciones de certificado |
| Registro/login/logout/sesión expirada y recarga | PASS | `chat.spec.ts:17`, `chat.spec.ts:41`, `chat.spec.ts:49`, `visual.spec.ts:20` |
| Creación, historial, búsqueda, renombrado y eliminación | PASS | `chat.spec.ts:21`, `chat.spec.ts:24`, `chat.spec.ts:45`, integración |
| Streaming progresivo y herramientas | PASS | Integración TCP real y UI con productor controlado |
| Desconexión, reconexión e idempotencia | PASS | Replay de 30 eventos; una invocación; retry explícito con la misma clave |
| Cancelación solicitada y confirmada | PASS con límite cooperativo | Productor bloqueado 20 s; consulta del estado y recuperación explícita en UI |
| UI ante 401/403/404/410/429/503/507 | PASS | Se distingue simulación de errores de la integración real en §4 |
| Axe: login, registro, chat y diálogos | PASS en alcance automatizado | Ocho reportes, cero infracciones; comprobaciones manuales descritas en §5 |
| Escritorio, tablet y móvil | PASS en viewport emulado | 1440/951/768/390 px, capturas reales Firefox |
| Solicitudes directas del navegador a AgentOS | Ninguna observada | `browser-security.json`: solicitudes de ambos usuarios al mismo origen |
| Errores JavaScript / hidratación | Ninguno observado | Eventos `pageerror` y mensajes de hidratación de ambos usuarios y escenario visual |
| Datos reales y archivos protegidos | PASS | Quince hashes idénticos, app.db idéntica, siete historiales sin propietario |

Las evidencias se encuentran en `artifacts/phase5/`. Los paths de pruebas de esta tabla son
relativos a `apps/web/tests/e2e/`. No se afirma cobertura exhaustiva de todos los navegadores,
dispositivos, lectores de pantalla o fallos posibles.

## 2. Ejecuciones y correspondencia con el código

| Grupo | Resultado de la última ejecución |
|---|---|
| Backend existente, incluidos TCP, concurrencia y seguridad | **222 passed**, 0 skipped, 1 advertencia JUnit no funcional; 63,26 s |
| Unitarias frontend | **16 passed**, 0 failed/skipped/todo |
| Integración HTTPS → Next → FastAPI → AgentOS 3.1.8 temporal | **8 passed** en el runner: siete subpruebas y su contenedor; 0 skipped |
| Playwright: flujo autenticado, chat, errores y recuperación | **PASS**, 36,0 s |
| Playwright: confianza TLS y pruebas negativas | **PASS**, 0,982 s |
| Playwright: mediciones visuales, teclado, recarga e historial | **PASS**, 2,7 s |
| Playwright total | **3 passed**, 0 skipped; workers=1, retries=0; 40,9 s |
| ESLint / TypeScript / build de producción | **PASS** |
| Auditoría npm | **0 vulnerabilidades** en el reporte conservado de la implementación |
| Marcadores sensibles en bundle final | **20 chunks**, 0 coincidencias con marcadores/URLs internos conocidos |

La última suite de navegador registra también solicitudes y errores del segundo usuario,
la expiración y el escenario visual (`visual-browser-security.json`), todos sin hallazgos.
La suite backend volvió a ejecutarse durante este cierre. Los tests de navegador se ejecutaron
contra la build de producción que contiene las correcciones de esta revisión. El manifiesto
`source-manifest.json` registra hashes de código, pruebas y configuración para contrastarlos
antes de otra auditoría. `backend-tests.xml` contiene el resultado individual de las 222 pruebas;
`playwright-results.json` contiene los tres escenarios, sus duraciones y estado individual.
Los logs `frontend-tests.txt`, `frontend-lint.txt`, `frontend-typecheck.txt`, `frontend-build.txt`
e `integration-tests.txt` conservan el resto de resultados.

Los primeros intentos fallaron por confianza TLS; otros detectaron el aviso borrado y supuestos
incorrectos del test sobre confirmación automática. El revisor independiente también detectó
que una alerta genérica del router permitía capturas prematuras de errores: se sustituyó por
espera del status HTTP exacto, aviso específico y fin del envío, y se repitió toda la suite. No se contaron como aprobados ni se
ocultaron mediante retries, skips o TLS desactivado. El reporte final corresponde a la última
suite completa aprobada. Los errores sintéticos existen solo en interceptores de pruebas.

## 3. TLS: causa, solución y comprobaciones negativas

El navegador integrado y Playwright usan perfiles independientes. Aceptar manualmente el
certificado en uno no instala una raíz confiable en el otro. Chromium rechazó el certificado
original con `ERR_CERT_AUTHORITY_INVALID`. No se reutilizó esa excepción como configuración.

La fixture ahora crea una **CA efímera separada** (2 días, CA:TRUE, keyCertSign/cRLSign) y un
certificado de servidor firmado por ella (1 día, CA:FALSE, serverAuth, SAN localhost y
127.0.0.1). Ambas claves privadas tienen permisos 0600 dentro de un directorio temporal.
El BFF valida el backend contra el archivo CA explícito, con verificación de hostname.
No se cambian cookies, TLS ni configuración del backend financiero real.

Playwright usa **Firefox 157.0**, con su binario oficial. `trusted-test.ts` crea un perfil nuevo,
importa únicamente la CA de la fixture mediante NSS `certutil -A ... -t C,,`, inicia el navegador
y elimina el perfil al terminar. No modifica el llavero de macOS, Firefox personal, Chrome ni
el navegador integrado. NSS 3.134 y NSPR 4.41 se instalaron desde Homebrew oficial como
herramientas de prueba; la aplicación no incorpora esas dependencias.

`route.fetch` utiliza el cliente TLS de Node, distinto del navegador. `scripts/e2e.mjs` inicia
el driver con `NODE_EXTRA_CA_CERTS=fixture.ca`. La confianza se limita a ese proceso y se
comprueba que la metadata corresponda a una fixture temporal de esquema 5. No se cambia la
confianza del sistema. No se usa `ignoreHTTPSErrors:true`, ningún flag de omisión de certificados,
`NODE_TLS_REJECT_UNAUTHORIZED=0` ni HTTP público como sustituto.

Pruebas negativas efectivas: perfil Firefox nuevo **sin importar CA** rechazado con error de
emisor desconocido; conexión Node con CA correcta y `servername=other.test` rechazada con
`ERR_TLS_CERT_ALTNAME_INVALID`. Se verifica además firma de la hoja, CA:FALSE y SAN localhost.
Las huellas SHA-256 y expiración están en `tls.json`; no se entregan claves privadas.
La confianza automática de Chromium/WebKit no se configuró ni se declara probada.

Referencias primarias: [Playwright: perfiles persistentes](https://playwright.dev/docs/api/class-browsertype#browser-type-launch-persistent-context),
[Mozilla: CA y certutil](https://support.mozilla.org/en-US/kb/setting-certificate-authorities-firefox),
[Node: NODE_EXTRA_CA_CERTS](https://nodejs.org/api/cli.html#node_extra_ca_certsfile).

## 4. E2E e integración: alcance real

El escenario principal registra Alice por UI, comprueba atributos Secure/HttpOnly/SameSite=Strict,
ausencia de la cookie en document.cookie, envío Enter y Shift+Enter, streaming, herramientas,
Markdown, tablas, matemáticas, código, copia y bloqueo de HTML script/enlaces javascript.
Renombra y busca la conversación; abre/cierra sidebar, la colapsa y recupera navegación móvil.
Bob se registra en otro contexto, no ve la conversación de Alice, sale y vuelve a iniciar sesión.
La expiración real se provoca adelantando únicamente el reloj de la fixture y se restaura después.
La tercera prueba recarga y reabre el historial sin una nueva ejecución.

La desconexión de navegador se reproduce mediante modo offline. La integración adicional cierra
un TCP real tras el primer fragmento, reconecta con cursor y compara resultado final con Sessions
API. Resultado: **218 ms** hasta primer contenido, **30 eventos** reproducidos, identificadores
sin duplicados, **una invocación** del agente para esa desconexión. No es una medición de Gemini.
Una respuesta POST perdida después del commit se comprueba por UI con la misma clave idempotente.
No se reenvía automáticamente una consulta incierta.

| Código | Evidencia UI | Evidencia del servidor |
|---|---|---|
| 401 | Expiración de sesión real y redirección a login | Auth/me y endpoints privados tras logout |
| 403 | Interceptor exclusivo del test muestra aviso y conserva borrador | Origin ajeno y CSRF incorrecto rechazados realmente por BFF/backend |
| 404 | Interceptor exclusivo del test muestra conversación no disponible | IDOR real para otro usuario y siete sesiones heredadas rechazados |
| 410 | Interceptor del GET SSE, tras consumir el stream real, provoca fallback al resultado JSON | Purga real del journal **temporal**, 410 efectivo y contenido final conservado |
| 429 | Interceptor exclusivo del test, aviso y Retry-After | Límites y concurrencia cubiertos por suite backend; no se fuerza carga masiva de navegador |
| 503 | Interceptor exclusivo del test, envío incierto y recuperación explícita | Fallos remotos sanitizados cubiertos por integración/backend |
| 507 | Interceptor exclusivo del test, aviso y borrador conservado | Presión de almacenamiento cubierta por suite backend; no se llena el disco real |

La integración usa Agno 3.1.8 real con JWT y persistencia exclusivamente temporal, modelo y
herramienta controlados. Ni producción ni el frontend contienen respuestas de fixture.
El error remoto no expone PRIVATE_FIXTURE_SECRET/Traceback; herramientas no exponen
TOOL_PRIVATE_DETAILS ni argumentos. El escaneo de bundle es de marcadores literales conocidos,
no una garantía universal de ausencia de secretos.

### Cancelación y reconexión: límites

Cancelar es una operación remota autenticada; desconectar SSE solo deja de recibir datos.
El productor bloqueado responde inicialmente **cancelling** y el servicio confirma cancelación
unos **19.927 ms** después, cuando el productor vuelve a cooperar. El test consulta el estado
real y pulsa Recuperar respuesta; la UI no inventa la confirmación ni promete detener un proveedor
no cooperativo. Si el stream acaba en cancelling, puede hacer falta esa recuperación explícita;
no hay polling permanente de la UI. El aviso ya no desaparece al iniciar la recuperación.

Los eventos retenidos se recuperan por su índice público; un snapshot sustituye contenido.
Un 410 recupera el resultado persistido y lo comunica. No se puede reconstruir cada evento
intermedio después de expirar el journal/buffer de Agno. Siguen vigentes los límites y estados
inciertos documentados en Fase 4R; no se amplían sus garantías desde el frontend.

## 5. Accesibilidad

Ocho reportes axe: login, registro, registro móvil, chat escritorio, chat móvil, historial móvil,
diálogo de renombrado y diálogo de eliminación. **Cero infracciones** en cada reporte.
Login y registro disponen de etiquetas; se comprueba el orden email→contraseña por teclado.
La región de mensajes tiene ahora rol semántico compatible con su nombre accesible.

Axe deja `aria-hidden-focus` como comprobación manual en los diálogos Radix. Se verificó que
Tab permanece dentro de renombrado (10 pasos), eliminación (8 pasos) y menú móvil (12 pasos),
que Escape cierra el menú y devuelve foco al botón que lo abrió y que el contorno visible mide
2 px. No se ocultó ese resultado incompleto del motor: los JSON originales se conservan.
La barra lateral puede contraerse/expandirse con botones etiquetados. Tabla desplazable con foco.

`prefers-reduced-motion: reduce` produce transición 0s y animación none en el control comprobado,
con tablas/contenido todavía visibles. El feedback de presión normal usa transform 120 ms;
no hay animación de entrada por token ni al navegar con teclado. Contraste de texto comprobado
por axe y revisión del render; no se añadieron colores de estado. Esto no equivale a certificación
WCAG ni sustituye una revisión con lector de pantalla, dispositivo físico o baja visión.

## 6. Revisión visual y skills

Se leyeron y aplicaron Taste, Impeccable y Emil Kowalski. Rutas/revisiones/hashes exactos:
`docs/phase5-skills.json`. No se activaron hooks. Se conserva la dirección fijada por el usuario,
no se reabre el concepto ni se añade acento. Las capturas proceden del navegador real, no de CSS.

- Taste lint: **0 FAIL / 0 WARN**. Las sondas y reglas originales se ejecutaron en la página
  mediante un adaptador Playwright/Firefox, con resultados crudos en `taste-browser.json`.
  No se afirma que se ejecutó el launcher CDP de Chrome. Sus dos hallazgos repetidos son
  `font-count` (Manrope + math + KaTeX_Main + mono de código) y `font-fallback: math`.
  Se revisan en contexto: MathML usa la familia genérica math para accesibilidad; KaTeX y
  monoespaciada responden a fórmulas/código exigidos. No son cuatro voces para la prosa.
  Manrope se comprueba cargada en todos los anchos. No se alteraron las reglas para ocultarlos.
- Impeccable: detector oficial una vez, **[]**; revisión independiente de acabado y documentación
  del sistema según su flujo. La revisión completa pidió recapturar errores prematuros y después dos correcciones materiales.
  El verdict pass final marcó ambas resolved, disposition ship, con alcance limitado a esas
  correcciones; no se presenta ese último pase como una auditoría técnica universal.
- Emil: lectura y controles antes que decoración, estados honestos, respuesta de presión breve,
  propiedades explícitas y respeto de movimiento reducido. Sin dependencias nuevas de animación.

| Antes | Después | Motivo de la corrección |
|---|---|---|
| Recuperar borraba el aviso de cancelación | El aviso pendiente se conserva y se actualiza al confirmarse | Distinguir solicitud de detención efectiva |
| Control Último mensaje superpuesto a fórmulas | Fila propia fuera del scroll de lectura | Evitar ocultar contenido financiero en tablet/móvil |
| Hover principal blanco #fff | Gris aprobado #A3A3A3, solo en botones habilitados | Respetar los seis valores fijados |
| aria-label sobre div genérico de mensajes | Región con nombre accesible | Semántica válida para tecnología asistiva |
| Preflight podía prevalecer sobre placeholder genérico | Selectores input::placeholder y textarea::placeholder explícitos | Asegurar gris exacto en la dirección Monochrome |

### Evidencias visuales

Capturas conservadas tanto en `artifacts/phase5/` como en `.impeccable/review/` para el revisor:

| Pantalla / estado | Archivos |
|---|---|
| Lectura al principio | `review-1440.png`, `review-951.png`, `review-768.png`, `review-390.png` |
| Código, fórmulas y final de respuesta | `chat-desktop.png`, `chat-768.png`, `chat-390.png` |
| Login / registro | `login-desktop.png`, `register-desktop.png`, `login-mobile.png`, `register-mobile.png`, `login-hover.png`, `register-hover.png` |
| Vacío y navegación | `empty-desktop.png`, `sidebar-collapsed.png`, `mobile-menu.png` |
| Carga y cancelación | `streaming-mobile.png`, `cancelled.png` |
| Retención y errores | `journal-expired.png`, `error-403.png`, `error-404.png`, `error-429.png`, `error-503.png`, `error-507.png` |

[Escritorio](../artifacts/phase5/review-1440.png) · [Tablet](../artifacts/phase5/review-768.png) · [Móvil](../artifacts/phase5/review-390.png) · [Hover login](../artifacts/phase5/login-hover.png).

Comprobados tipografía legible, columna de lectura y compositor alineados, cifras a la derecha,
tabla adaptable, fórmulas y código desplazables, sidebar y menús sin solapamiento de controles.
Las regiones de conversación tienen scroll propio; se capturan tanto principio como final.
No hay desbordamiento horizontal del documento a 1440/951/768/390. La medición de colores de
texto, fondos, bordes pintados y placeholders renderizados no detectó componentes RGB distintos.
La emulación de viewport no constituye prueba en un teléfono físico ni del teclado virtual móvil.

## 7. Archivos cambiados durante estas verificaciones

- `scripts/serve_phase5_fixture.py`: CA/hoja separadas, permisos de claves y metadata CA.
- `scripts/run_phase5_fixture.py`: BFF de pruebas confía en la CA de la fixture.
- `apps/web/scripts/e2e.mjs` (nuevo): CA explícita para el driver Node y guardas de fixture.
- `apps/web/playwright.config.ts`, `package.json`: runner y navegador Firefox, TLS estricto.
- `apps/web/tests/e2e/trusted-test.ts` (nuevo): perfil NSS efímero y limpieza.
- `apps/web/tests/e2e/tls.spec.ts` (nuevo): confianza y casos negativos.
- `apps/web/tests/e2e/visual.spec.ts` (nuevo): sondas Taste, capturas, teclado y recarga.
- `apps/web/tests/e2e/chat.spec.ts`: auth, errores, recuperación, cancelación, axe y evidencias.
- `apps/web/tests/integration.ts`: cadena TLS contra CA raíz explícita.
- `apps/web/src/components/chat.tsx`: aviso de cancelación y rol de la región de mensajes.
- `apps/web/src/app/globals.css`: placeholders monocromáticos, hover de token aprobado y control de último mensaje fuera del área de lectura.
- `apps/web/README.md`, este informe y evidencias `artifacts/phase5/`, `.impeccable/review/`.
- `DESIGN.md` y `.impeccable/design.json`: tokens y reglas del sistema visual implementado.

No se cambió `agent-ui`, código financiero, modelo Gemini, ChromaDB ni configuración de
producción. La lista completa de archivos de la implementación Fase 5 se registra en el
manifiesto de fuentes, separada de estas correcciones puntuales.

## 8. Conservación

`preservation.json`: **15/15 hashes idénticos** a la línea base; agentos.py, sesiones.db,
WAL/SHM y todas las colecciones ChromaDB protegidas conservados. `app.db` real también conserva
su hash. No se abrió la persistencia SQLite protegida para pruebas: se compararon sus bytes.
La copia consistente de sesiones, abierta con `mode=ro&immutable=1`, contiene **7 sesiones, las
7 con user_id NULL**. Los hashes idénticos de DB/WAL/SHM vinculan esa evidencia a la fuente
preservada. La integración rechaza los siete IDs heredados **sintéticos** para ambos usuarios;
no se atribuye ese test a consultas contra historiales reales.

Solo se migró esquema 4→5 en bases temporales, con backup anterior consistente. No se crearon
usuarios/conversaciones permanentes en bases reales. No hubo Gemini real, consumo de cuota,
commits, push, despliegue ni avance a Fase 6. Los servicios reiniciados pertenecían únicamente
a esta fixture desechable; no se terminaron servicios financieros antiguos ni se cambiaron sus puertos.

## 9. Reproducción local y limitaciones pendientes

Ver `apps/web/README.md`. Resumen, desde la raíz:

```sh
npm --prefix apps/web run build
.venv/bin/python -B scripts/run_phase5_fixture.py
# En otra terminal, usando la ruta fixture.json impresa por el proceso:
FINANZAS_FIXTURE_JSON=/ruta/temporal/fixture.json npm --prefix apps/web run test:e2e
FINANZAS_FIXTURE_JSON=/ruta/temporal/fixture.json npm --prefix apps/web run test:integration
npm --prefix apps/web test
RUN_LOCAL_HTTP_TESTS=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B -m pytest apps/backend/tests -q
```

Requiere build, Node compatible, Firefox oficial de Playwright y NSS certutil. El launcher rechaza
puertos ocupados y detiene solo sus hijos con Ctrl+C; puede quedar su directorio temporal si se fuerza la salida del backend.
Si queda el directorio impreso de la fixture, verificar antes que los procesos terminaron
y que `lsof +D /ruta/exacta/de/la/fixture` no muestre archivos abiertos; eliminar únicamente
ese directorio desechable. No aplicar este procedimiento a bases reales.
La CA se regenera al reiniciar: un navegador manual necesita confiar de nuevo en esa identidad;
Playwright prepara su propio perfil automáticamente. No debilitar cookies para usar HTTP.

Límites abiertos: cobertura automática Firefox (Chromium/WebKit no comprobados con esta build),
lectores de pantalla y teléfonos/teclado virtual físicos no probados; ausencia de pruebas de
carga de navegador sostenidas o proveedores financieros reales. Los HTTP 429/503/507 de UI son
inyectados; la lógica de servidor se verifica por separado. Sin garantía sobre detención de un
proveedor no cooperativo ni reconstrucción de eventos que ya expiraron. Permanecen las reservas
de Fase 2 sobre atomicidad del registro y política de enumeración de correos. Esta prueba HTTPS
real local resuelve la evidencia TLS de este entorno aislado; no certifica TLS de despliegue.
Los servicios de la fixture final se detuvieron al terminar; sus bases, claves y CA temporales
se eliminaron manualmente después de comprobar ausencia de procesos/archivos abiertos.
En este entorno, el cierre dejó directorios temporales; se retiraron los cinco usados por
esta tarea, sin cambiar código del launcher. Esta limitación de limpieza queda pendiente
(baja severidad, herramientas de pruebas). Permanecen los reportes y 27 capturas exportadas.
La base app.db real sigue sin migrar: usar únicamente la migración explícita con respaldo y el
launcher seguro documentado cuando el operador autorice la ejecución financiera real.

## 10. Dictamen y recomendación

La revisión independiente de Impeccable devolvió inicialmente **recapture** para las evidencias
HTTP prematuras. Corregido el test y repetida la suite, realizó revisión completa y pidió dos
correcciones: control de último mensaje que tapaba fórmulas y hover fuera de los seis tonos.
Tras el lote de correcciones, rebuild y capturas nuevas, el **verdict pass** puntuó ambas
**resolved**, `disposition: ship`, sin regresiones visibles atribuibles a ellas. Ese último
veredicto cubre los dos cambios puntuados, no sustituye las otras verificaciones técnicas.
El registro está en `artifacts/phase5/impeccable-review.md`.

Recomiendo presentar la Fase 5 para **aprobación exclusivamente de desarrollo local** con las
limitaciones de §9. Las verificaciones pendientes de este cierre cuentan con resultados y
capturas reproducibles. No recomiendo interpretar esta entrega como autorización de producción,
conformidad WCAG exhaustiva, soporte probado de todos los navegadores ni solución de las reservas
de registro/enumeración. La decisión de cierre pertenece al usuario. Me detengo para su auditoría.
