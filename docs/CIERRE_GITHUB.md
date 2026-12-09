# Cierre y preparación para GitHub

Fecha: 9 de diciembre de 2026 · Destino: https://github.com/Georgeco31/finanzas.git.

## Alcance

Se preparó el código para revisión y commit por el autor. **No se ejecutaron commits, push ni despliegues.** La instalación personal, conversaciones, bases vectoriales, claves y capturas permanecen en el disco y fuera del índice Git.

## Apagado

Se identificaron por PID y línea de comando el lanzador financiero, FastAPI, AgentOS, Next y Firefox del perfil del proyecto. Se enviaron señales de cierre únicamente a esos procesos: SIGINT al lanzador Python para que cerrara sus hijos y SIGTERM a Next y al controlador Firefox que dispone de manejador de cierre. Se verificó su terminación y la liberación de los puertos 3000, 7777, 7778, 8443 y 9443.

Durante el cierre se levantaron servicios desechables para probar una instalación nueva; su cierre y la comprobación final de puertos se registran al terminar las pruebas. No se borraron bases, logs, respaldos ni capturas.

## Cambios preparados

- `.gitignore`: secretos y .env reales, identidades TLS/firma, SQLite y sidecars, Chroma, respaldos, dependencias, build/cachés y evidencias locales.
- `.env.example`: solo un valor de sustitución, sin credenciales.
- `requirements.txt` y `requirements-dev.txt`: runtime Python completo y dependencias de pruebas; se comprobó su instalación en un entorno nuevo y `pip check`.
- `scripts/setup_local.py`: inicialización segura para instalación sin persistencia; conserva una clave válida previa y rechaza bases existentes.
- `scripts/index_knowledge.py`: indexación separada, con autorización explícita de consumo y respaldo anterior.
- `scripts/backup_phase2.py`: admite historial nuevo todavía sin tabla Agno; conserva el mecanismo de copias raw y consistentes.
- `scripts/smoke_auth.py`: usa la CA, en vez del certificado hoja, para verificar TLS. Sigue siendo una prueba optativa que crea una cuenta, y **no se ejecutó sobre datos reales en este cierre**.
- `scripts/audit_staging.py`: inspecciona bytes del índice, rutas privadas, claves locales conocidas, identificadores de usuarios locales y patrones habituales, sin imprimir valores.
- Tres pruebas nuevas de preparación inicial, conservación de clave y rechazo de persistencia existente.
- README principal en español, guía técnica vigente y READMEs breves de cada componente. Se marcaron informes anteriores como registros históricos; el cliente agent-ui se conserva como referencia.

No se reorganizó ni se sustituyó la arquitectura funcional. La lista exacta preparada para commit está en [ARCHIVOS_PREPARADOS.txt](ARCHIVOS_PREPARADOS.txt).

## Seguridad

No existía repositorio Git local al comenzar: se creó `main` sin commits y se configuró `origin`. La consulta `git ls-remote --symref` terminó correctamente sin anunciar referencias: no se detectó historial remoto que reconciliar. Esto describe las referencias visibles en el momento de la consulta, no garantiza que el remoto no cambie después.

Los archivos privados locales no se eliminaron ni se incorporaron al índice. Las capturas y reportes detallados bajo artifacts, .impeccable y .taste-skill se mantienen locales, excluidos en conjunto; los únicos recursos binarios candidatos del código son un favicon histórico y la fuente Manrope con su aviso OFL.

El escaneo del índice compara además las claves locales reales sin mostrarlas. Las claves de prueba generadas por los tests son datos sintéticos y no se distribuyen claves operativas. La auditoría por patrones no constituye una garantía matemática de ausencia de secretos. No se detectaron credenciales reales en los archivos preparados. No hay historial local anterior que revisar ni referencias remotas visibles con contenido expuesto. Si el autor hubiese compartido una clave por otro medio o descubre una exposición anterior, debe revocarla/rotarla; no se reescribió ningún historial remoto.

## Reproducibilidad

Se creó una copia usando únicamente archivos no ignorados y un entorno Python nuevo. La preparación creó bases vacías, clave de firma y certificados propios. El arranque HTTPS de AgentOS y FastAPI pasó con una clave ficticia y red externa bloqueada: respondió 401 esperado en la ruta protegida. No utilizó las claves/bases del autor. Next se instaló desde su lockfile y compiló también desde esa copia.

La copia de pruebas usa el entorno Python nuevo mediante un enlace `.venv` local solo dentro del directorio de evidencia; el repositorio no contiene ese enlace ni el entorno. Cada estudiante crea su propio .venv mediante los comandos del README.

Los requisitos fijan dependencias directas Python; sus dependencias transitivas se resuelven por pip. El lockfile npm fija el frontend. Se comprobaron instalación y ejecución en este Mac con Python 3.12, sin afirmar una matriz de versiones/macOS/arquitecturas no probada. Se reutilizó el Firefox oficial de Playwright instalado en el equipo, sin reutilizar perfiles personales ni confianza macOS.

La preparación/indexación real con Google no se ejecutó en este cierre. En una instalación nueva, Chroma empieza sin los documentos vectorizados: el usuario debe autorizar embeddings y ejecutar el comando explícito del README. El catálogo Google se validó en la fase anterior; durante este cierre no se hicieron llamadas reales a Google.

## Publicación por el autor

Revisar primero:

```sh
git status --short
.venv/bin/python scripts/audit_staging.py
git diff --cached --stat
git diff --cached --check
git ls-remote --symref origin
```

Si el remoto sigue sin referencias y el índice coincide con la revisión:

```sh
git commit -m "Preparar Finanzas AI v2.0 para publicación académica"
git push -u origin main
```

Si Git solicita identidad, configura tu nombre y correo en el ámbito local antes del commit. Si aparecen ramas remotas nuevas, detente y revisa su historial; no uses push forzado ni sobrescribas cambios ajenos.

## Límites pendientes

La funcionalidad de Gemini y la indexación consumiendo cuota no forman parte de este cierre; las pruebas controladas no equivalen a resultados reales del proveedor. No se aportó el Word para contraste literal. HTTPS está diseñado para localhost, no para despliegue público. Axe complementa pruebas de teclado pero no certifica accesibilidad integral. El autor debe elegir la licencia del código propio si desea otorgar permisos de reutilización; se conservan los avisos de terceros.


## Resultados ejecutados en este cierre

| Comprobación | Resultado |
|---|---|
| Backend de la instalación original, con pruebas TCP e instalación nueva | **231 passed**, 0 skipped, 1 advertencia JUnit, 67,19 s |
| Backend desde la copia nueva y entorno Python nuevo | **231 passed**, 0 skipped, 1 advertencia de deprecación OpenTelemetry, 67,08 s |
| Unitarias frontend desde copia nueva | **16 passed**, 0 fallos |
| Integración HTTPS desde copia nueva | **8 passed**, 0 fallos, 22,30 s |
| E2E Firefox desde copia nueva | **3 passed**, 0 fallos, 45,3 s |
| Auditorías axe del E2E nuevo | **8**, 0 infracciones; tres reportes con comprobaciones manuales pendientes del motor |
| ESLint, TypeScript y build | Aprobados en instalación original y copia nueva |
| Instalación Python nueva + pip check | Aprobados, sin requisitos rotos |
| npm ci y build desde lockfile en copia nueva | Aprobados |
| Preparación de bases, clave y TLS nuevos | Aprobada, sin datos/identidades privadas reutilizados |
| Arranque nuevo AgentOS/FastAPI HTTPS sin red externa | Aprobado, ruta protegida devuelve 401 esperado |
| Preservación de instalación original | **20/20 hashes idénticos** tras el apagado |

Las tres pruebas backend adicionales al cierre anterior verifican preparación inicial, respaldo con historial vacío, conservación de clave y rechazo de persistencia previa. No se ejecutaron llamadas reales de generación, catálogo ni embeddings Google en este cierre. La indexación con cuota continúa siendo un paso explícito del operador.

Npm informó políticas de scripts de instalación pendientes para tres paquetes en este equipo; no impidieron instalar, ejecutar unitarias ni compilar. No se autorizaron scripts adicionales globalmente. La advertencia de OpenTelemetry es de una dependencia transitiva, sin fallo de aserciones. Las comprobaciones manuales axe sobre aria-hidden-focus se complementan con las pruebas de foco/teclado E2E, sin afirmar certificación WCAG.

Evidencia local excluida de Git: `artifacts/github-close/` contiene logs de instalación/pruebas, hashes de preservación y resultados de arranque nuevo. Las capturas nuevas se guardaron únicamente en la copia de pruebas dentro de ese directorio, sin sobrescribir las capturas académicas anteriores.

La revisión final del índice prepara **203 archivos**: código del agente, backend y frontend, cliente histórico conservado, seis documentos financieros, pruebas, scripts, requisitos/lockfiles, avisos de terceros y documentación. No incluye .env real, claves, certificados, bases, dependencias, logs ni capturas. No hay commits locales; la rama inicial es main y origin apunta al destino solicitado.

## Comprobación final de entrega

Tras terminar todas las pruebas, la aplicación real y la fixture están **apagadas**. No hay listeners en 3000, 7777, 7778, 8443 ni 9443, ni siguen activos los PID identificados de sus lanzadores/servicios. La auditoría final del índice aprobó los 203 archivos; `git diff --cached --check` no informó errores, el inventario coincide exactamente con el índice y no hay cambios sin staging. Se repitió la comparación de los 20 archivos protegidos: todos conservan sus hashes. Git no tiene HEAD/commits y no se realizó ninguna publicación.
