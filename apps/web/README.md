# Frontend Next.js de Finanzas AI v2.0

Interfaz propia Monochrome Dark con React, TypeScript y Tailwind. El BFF valida la API FastAPI por HTTPS usando `.local-tls/ca.pem`; el navegador no accede a AgentOS ni recibe claves internas.

Guías vigentes: [instalación completa](../../README.md), [arquitectura y seguridad](../../docs/GUIA_TECNICA.md), [cierre y resultados](../../docs/CIERRE_GITHUB.md).

Desde la raíz:

```sh
npm --prefix apps/web ci
npm --prefix apps/web run build
npm --prefix apps/web start
```

URL: https://localhost:3000, solo loopback. Preparar TLS y backend primero siguiendo el README. Usar `node scripts/open_local_browser.mjs` para la confianza Firefox aislada; no se instala CA en macOS ni se permite HTTP público.

Pruebas unitarias: `npm --prefix apps/web test`. La fixture HTTPS, integración y E2E se ejecutan según el README raíz, secuencialmente y sin Google. Los reportes/capturas se generan localmente y se excluyen de Git.
