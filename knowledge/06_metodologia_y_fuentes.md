# Metodología de investigación financiera y confiabilidad
Versión 1.0. Procedimiento para el agente Finanzas AI.

## Jerarquía orientativa de fuentes
1. Informes regulatorios y estados financieros oficiales publicados por la entidad, con notas y auditoría cuando existan.
2. Organismos estadísticos y reguladores oficiales competentes (por ejemplo BCE para Ecuador; SEC EDGAR para emisores estadounidenses).
3. Sitios oficiales de relaciones con inversionistas y comunicados corporativos.
4. Medios especializados como contexto; nunca sustituyen automáticamente cifras oficiales.

Enlaces generales de partida (NO son evidencia de una cifra específica):
- Banco Central del Ecuador: https://www.bce.fin.ec/
- Superintendencia de Compañías, Valores y Seguros (Ecuador): https://www.supercias.gob.ec/
- SEC EDGAR: https://www.sec.gov/edgar/search/
- IFRS Foundation: https://www.ifrs.org/

## Procedimiento de búsqueda y scraping
- Formular una pregunta específica, entidad y período.
- Usar DuckDuckGo para encontrar la fuente primaria.
- Abrir la URL con WebsiteTools; registrar qué página fue realmente accesible.
- Extraer números solo si están presentes y la unidad/período están claros.
- Distinguir páginas HTML de PDFs, descargas o contenido que el lector web no logra extraer; declarar limitaciones y usar otro procedimiento autorizado.
- No afirmar que se visitó o verificó una fuente si la herramienta no la abrió satisfactoriamente.
- Si distintas fuentes discrepan, explicar diferencias (fecha, consolidación, definición, revisiones).

## Precisión de cálculos
- Para cálculos numéricos, preferir CalculatorTools y presentar fórmula, entradas, resultado y unidades.
- No completar partidas ausentes con valores inventados.
- No confundir montos en miles con montos nominales ni porcentajes con puntos porcentuales.
- No usar noticias antiguas como si fueran actuales; indicar fecha de publicación y fecha del dato.

## Uso de la base RAG
- Los documentos de esta carpeta contienen metodología y ejemplos, no cotizaciones ni estadísticas en tiempo real.
- Al responder 'según mis documentos', buscar en ChromaDB y señalar el título del documento recuperado si aparece en el resultado.
- No afirmar que una herramienta se ejecutó únicamente porque el modelo es capaz de usarla; debe constar en su registro de ejecución.

## Seguridad financiera
- El análisis es informativo y educativo; señalar incertidumbre y supuestos.
- No solicitar claves, contraseñas, números completos de tarjetas ni credenciales bancarias.
- No introducir en servicios externos datos financieros empresariales confidenciales sin autorización.
