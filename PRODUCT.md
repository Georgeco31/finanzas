# Finanzas AI
<!-- impeccable:product-schema 1 -->

## Platform
web

## Stack
Next.js, TypeScript y Tailwind CSS en apps/web; backend FastAPI autenticado y AgentOS privado.

## Users
Usuario autenticado que consulta y relee respuestas financieras extensas. Idioma de interfaz: español.
El público profesional específico no está definido; no se atribuyen perfiles ni clientes ficticios.

## Product Purpose
Consultar finanzas mediante conversaciones propias y recuperar respuestas sin reenviar ejecuciones inciertas.

## Operating Context
Desarrollo local. Interfaz de lectura prolongada, escritorio y móvil. Registro/login, historial,
conversaciones, compositor multilínea, streaming, herramientas, cancelación y recuperación.

## Capabilities and Constraints
Solo APIs públicas FastAPI. Cookies HttpOnly y CSRF. Propiedad por usuario. Sin acceso del navegador
a AgentOS, sin secretos en bundle y sin datos simulados en producción. Sin Gemini real en pruebas.
Siete historiales heredados sin propietario siguen inaccesibles. No tocar herramientas, ChromaDB
ni Gemini. No commit, push, despliegue ni Fase 6. Esquema 5: migración explícita con respaldo;
pruebas exclusivamente en persistencia temporal. Las reservas de Fase 2 siguen pendientes.

## Brand Commitments
Finanzas AI. Monochrome Dark: #101010, #191919, #262626, #383838, #F5F5F5 y #A3A3A3.
Solo negro, blanco y grises, sin acentos, neón, gradientes decorativos o efectos excesivos.
Aplicación de trabajo y lectura, no dashboard genérico. UI propia; agent-ui solo referencia.

## Evidence on Hand
Contratos y pruebas apps/backend. Autorización detallada del usuario para Fase 5 y skills.
No hay testimonios, métricas de negocio ni contenido financiero real autorizado para demostraciones.

## Product Principles
Privacidad por usuario; estados honestos; lectura antes que decoración; recuperación sin duplicar;
controles funcionales y accesibles. Todos los hechos anteriores proceden del brief aprobado.
