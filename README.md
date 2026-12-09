# Finanzas AI v2.0

Asistente financiero académico en español con Google Gemini, Agno / AgentOS, FastAPI y una interfaz propia Next.js **Monochrome Dark**. Permite conversar sobre finanzas, consultar seis documentos metodológicos y utilizar herramientas de búsqueda, lectura web y cálculo, con conversaciones privadas y persistentes.

**Autor:** George Albert Correa Quiroz · **Ingeniería de Software, ULEAM** · Práctica 2.

El proyecto ayuda a organizar análisis e interpretar conceptos financieros en una interfaz con historial. Sus respuestas requieren revisión humana; no garantiza rendimientos ni sustituye asesoramiento profesional.

## Funcionalidades

- Registro, inicio y cierre de sesión; contraseñas Argon2id.
- Cookies `HttpOnly`, `Secure`, `SameSite=Strict`, protección CSRF y aislamiento por usuario.
- Crear, seleccionar, buscar, renombrar y eliminar lógicamente conversaciones.
- Respuestas progresivas mediante SSE, estados de herramientas, recuperación y cancelación.
- Markdown, tablas, código y fórmulas matemáticas.
- Historial SQLite y documentos financieros en ChromaDB.
- HTTPS local, servicios limitados a loopback y JWT para AgentOS privado.

## Tecnologías y arquitectura

Python 3.12; Agno 3.1.8; Gemini `gemini-3.5-flash-lite`; embeddings `gemini-embedding-001` de 1536 dimensiones; ChromaDB; FastAPI; SQLite; Next.js 15, React 18, TypeScript y Tailwind. Las versiones están en los requisitos Python y los archivos package/lock de `apps/web`.

```mermaid
flowchart LR
    B[Firefox con perfil aislado] -->|HTTPS localhost:3000| W[Next.js y BFF]
    W -->|HTTPS localhost:8443, CA explícita| F[FastAPI]
    F --> A[(app.db)]
    F -->|HTTP 127.0.0.1:7777, JWT interno| O[Agno / AgentOS privado]
    O --> S[(sesiones.db)]
    O --> G[Google Gemini]
    O --> C[(ChromaDB)]
    K[knowledge: seis documentos] -->|indexación explícita| C
    O --> T[DuckDuckGo / Website / Calculator]
```

El navegador solo accede al mismo origen Next. HTTP se utiliza exclusivamente en el salto privado FastAPI→AgentOS, protegido con JWT y loopback. Los dos listeners públicos locales requieren HTTPS.

```text
agentos.py                 Agente, modelo, herramientas y configuración ChromaDB
apps/backend/              FastAPI, autenticación, conversaciones y SSE
apps/backend/tests/        Pruebas backend e integración con Agno controlado
apps/web/                  Frontend propio Next.js y BFF HTTPS
apps/web/tests/            Unitarias, integración HTTPS y E2E Firefox
knowledge/                 Seis documentos financieros Markdown
scripts/                   Preparación, arranque, respaldo, migración y pruebas
requirements*.txt          Dependencias Python de la instalación completa
docs/                      Guía técnica, cierre e informes históricos
agent-ui/                  Cliente anterior conservado como referencia; no se ejecuta
```

Los datos, secretos, certificados, dependencias y capturas locales están excluidos de Git. Cada estudiante crea su propia instalación; no necesita las bases ni las claves del autor.

## Requisitos en macOS

- Git, Python **3.12**, Node.js **22 o posterior** y npm.
- OpenSSL disponible en PATH.
- Acceso a internet para descargar dependencias y una API key de Google para usar el agente real.
- Firefox de Playwright y NSS `certutil` para el navegador con confianza aislada y los E2E.

Si usas Homebrew, puedes instalar las herramientas con `brew install python@3.12 node openssl@3 nss`. No es necesario instalar una autoridad certificadora en el llavero de macOS. El script busca `certutil` en `/opt/homebrew/bin/certutil` por defecto; en un Mac Intel o instalación distinta configura `FINANZAS_CERTUTIL` con la ruta que devuelve `command -v certutil`.

## Instalación nueva

Ejecuta los siguientes pasos desde la raíz de una **copia nueva**. No ejecutes la preparación inicial sobre bases existentes.

### 1. Clonar y preparar dependencias

```sh
git clone https://github.com/Georgeco31/finanzas.git
cd finanzas
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
npm --prefix apps/web ci
(cd apps/web && npx playwright install firefox)
export FINANZAS_CERTUTIL="$(command -v certutil)"
```

`requirements-dev.txt` incluye el runtime completo y pytest. Para ejecutar sin pruebas Python, basta `requirements.txt`. El cliente anterior `agent-ui` no requiere instalación para Finanzas AI v2.0.

### 2. Configurar Gemini de forma privada

```sh
cp .env.example .env
chmod 600 .env
```

Edita `.env` localmente y reemplaza el valor de ejemplo de `GOOGLE_API_KEY` por tu propia clave. No publiques este archivo ni pegues secretos en capturas. El lanzador carga `.env`; una variable exportada en la misma terminal tiene prioridad. Los procesos del agente reciben la clave mediante el entorno, nunca mediante argumentos públicos del comando.

El catálogo puede verificarse opcionalmente con `python scripts/check_google_models.py`: realiza una llamada autenticada de catálogo, sin generación ni embeddings. Informa ausencia de configuración, autenticación/permisos, cuota/rate limit y errores de proveedor/red. Que un modelo aparezca no garantiza cuota para utilizarlo.

### 3. Crear persistencia vacía y clave de firma

```sh
python scripts/setup_local.py
```

Crea `app.db` en esquema 5, un `sesiones.db` vacío y `.runtime/agentos-signing.key` aleatoria (0600, directorio 0700). **Rechaza instalaciones con persistencia existente**; no reinicializa bases. Si ya hay una clave válida en una instalación sin bases, la conserva. Agno crea las tablas de historial cuando se utilizan por primera vez.

Para una instalación antigua, consulta [migraciones y preservación](docs/GUIA_TECNICA.md#migraciones-y-preservación). No copies claves, bases ni usuarios de otra persona.

### 4. Preparar HTTPS local

```sh
python scripts/prepare_local_tls.py
```

Genera una CA local y un certificado para localhost/127.0.0.1/::1 en `.local-tls/`, sin instalar confianza del sistema. La hoja dura 90 días; las claves tienen permisos 0600. Rechaza sobrescribir archivos TLS existentes. Next confía en `.local-tls/ca.pem` para verificar FastAPI. Para renovar, inspecciona y conserva una copia de la identidad anterior antes de preparar otra; no borres la carpeta a ciegas.

### 5. Preparar conocimiento financiero

La configuración apunta a `base_vectorial_finanzas_v1`, colección `finanzas_metodologia_v1`, y a los seis documentos de `knowledge/`. La base privada del autor no se distribuye.

**Este paso envía documentos a Google y puede consumir cuota de embeddings.** Ejecútalo solo si aceptas ese consumo, con los servicios detenidos:

```sh
python scripts/index_knowledge.py --allow-embedding-cost
```

Realiza respaldo antes de abrir la persistencia y usa `skip_if_exists=True`. No indexa automáticamente al iniciar la aplicación. Si el proveedor falla, revisa el resultado: no se presupone que todos los documentos se hayan insertado. No cambies modelo o dimensión de embeddings sobre una colección existente sin planificar una migración.

Puedes ejecutar las pruebas con modelo controlado sin clave ni indexación. Una instalación sin indexar puede arrancar, pero no tendrá el conocimiento financiero preparado.

## Ejecutar la aplicación

Terminal 1, desde la raíz:

```sh
.venv/bin/python scripts/start_finanzas.py --check
.venv/bin/python scripts/start_finanzas.py
```

El lanzador inicia AgentOS privado, comprueba autenticación/permisos y después inicia FastAPI HTTPS. Rechaza puertos ocupados y configuraciones inseguras; no mata procesos anteriores ni migra bases automáticamente.

Terminal 2:

```sh
npm --prefix apps/web run build
npm --prefix apps/web start
```

Terminal 3, para confiar en la CA únicamente en el perfil Firefox del proyecto:

```sh
export FINANZAS_CERTUTIL="$(command -v certutil)"
node scripts/open_local_browser.mjs
```

| Servicio | Dirección |
|---|---|
| Interfaz para el usuario | **https://localhost:3000** |
| API FastAPI pública local | https://localhost:8443 |
| AgentOS privado | http://127.0.0.1:7777, acceso interno autenticado |

Se escucha solo en `127.0.0.1`. Usa `localhost` en las URLs HTTPS. Un navegador sin la CA rechaza el certificado: abre el perfil aislado; no desactives TLS ni cambies a HTTP. No ejecutes `python agentos.py` ni uvicorn por separado: el acceso soportado es el lanzador seguro.

### Detener

Pulsa **Ctrl+C** en la terminal Next y después en la del lanzador backend. Este detiene únicamente sus hijos AgentOS/FastAPI. Cierra Firefox o pulsa Ctrl+C en su terminal. No uses `killall python`, `killall node` ni cierres procesos ajenos.

Comprueba los puertos:

```sh
lsof -nP -iTCP:3000 -iTCP:7777 -iTCP:8443 -sTCP:LISTEN
```

Sin salida significa que no hay listeners en esos puertos. Conserva tus bases y certificados al cerrar.

## Ejemplos de uso

Después de registrarte y crear una conversación:

- «Con ingresos de 2.000 y gastos de 1.200 mensuales, calcula mi tasa de ahorro y explica los supuestos».
- «Explica razón corriente, prueba ácida y capital de trabajo con un ejemplo».
- «Consulta la metodología de análisis vertical y horizontal de la base de conocimiento».
- «Calcula el valor futuro de 1.000 al 5 % anual durante dos años».

Enviar mensajes reales puede consumir generación y embeddings. La búsqueda y lectura web también requieren red. Revisa fechas, fuentes, moneda, supuestos y cálculos.

## Pruebas sin cuota de Gemini

```sh
RUN_LOCAL_HTTP_TESTS=1 .venv/bin/python -B -m pytest apps/backend/tests -q
npm --prefix apps/web test
npm --prefix apps/web run lint
npm --prefix apps/web run build
npm --prefix apps/web run typecheck
```

Los tests backend utilizan bases temporales y modelos controlados; `RUN_LOCAL_HTTP_TESTS=1` habilita pruebas de sockets loopback y no habilita HTTP en la aplicación real. Requieren permiso local para abrir sockets.

Para integración HTTPS y navegador, primero crea los directorios de evidencia y arranca la fixture:

```sh
mkdir -p artifacts/phase5
.venv/bin/python -B scripts/run_phase5_fixture.py
```

En otra terminal asigna **la ruta real de fixture.json impresa por ese comando**:

```sh
export FINANZAS_FIXTURE_JSON='/ruta/impresa/fixture.json'
npm --prefix apps/web run test:integration
npm --prefix apps/web run test:e2e
```

Ejecuta las dos suites **secuencialmente**: comparten un contador global de la fixture. La fixture usa Agno real con modelo y herramientas controlados, SQLite y CA temporales. Los E2E importan esa CA en un perfil Firefox efímero, con validación TLS activa. Ctrl+C en su lanzador detiene los servicios de prueba. No mezcles la fixture con los servicios financieros reales en los mismos puertos. Las capturas generadas son evidencia controlada, no respuestas de Gemini.

## Seguridad y limitaciones

- `.gitignore` excluye secretos, claves, TLS, SQLite/WAL/SHM, ChromaDB, respaldos, dependencias, cachés, logs y evidencias/capturas locales.
- HTTPS local no es una configuración de despliegue público. No se ha implementado correo de verificación ni recuperación de contraseña.
- Historiales antiguos sin propietario no se adjudican a nuevas cuentas.
- Desconectar SSE no cancela el trabajo; cancelar depende de la cooperación del proveedor. Eventos cuyo journal ha expirado no siempre pueden reconstruirse.
- No se garantiza calidad factual, disponibilidad externa, cuota de Google ni resultados financieros.
- La instalación de dependencias y el arranque sin generación se verifican de forma separada de las pruebas reales de Gemini. Consulta los resultados y límites en [cierre](docs/CIERRE_GITHUB.md).
- No se incluye una licencia nueva para el proyecto. Los avisos de terceros existentes, como Manrope y el cliente anterior, se conservan; el autor debe decidir la licencia de su código antes de ofrecer permisos de reutilización.

## Documentación

- [Guía técnica vigente](docs/GUIA_TECNICA.md).
- [Cierre, seguridad y preparación de GitHub](docs/CIERRE_GITHUB.md).
- [Validación anterior de HTTPS](docs/VALIDACION_FINAL.md), registro histórico.
- Los informes `PHASE*` y `phase5-results.md` conservan evidencia histórica; sus instrucciones de fases anteriores no sustituyen esta guía.
