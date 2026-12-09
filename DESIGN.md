---
name: Finanzas AI
description: Monochrome Dark para trabajo y lectura financiera.
colors:
  ground: "#101010"
  sidebar: "#191919"
  surface: "#262626"
  border: "#383838"
  text: "#F5F5F5"
  muted: "#A3A3A3"
typography:
  body:
    fontFamily: "Manrope, Arial, sans-serif"
    fontSize: "14px"
    lineHeight: 1.5
  reading:
    fontFamily: "Manrope, Arial, sans-serif"
    fontSize: "16px"
    lineHeight: 1.85
  headline:
    fontFamily: "Manrope, Arial, sans-serif"
    fontSize: "30px"
    fontWeight: 500
    lineHeight: 1.3
    letterSpacing: "-1px"
  title:
    fontFamily: "Manrope, Arial, sans-serif"
    fontSize: "28px"
    fontWeight: 500
    lineHeight: 1.35
    letterSpacing: "-.8px"
  label:
    fontFamily: "Manrope, Arial, sans-serif"
    fontSize: "13px"
    fontWeight: 500
  code:
    fontFamily: "ui-monospace, SFMono-Regular, Consolas, monospace"
    fontSize: ".86em"
rounded:
  control: "8px"
  container: "16px"
spacing:
  control-gap: "10px"
  content-gutter: "24px"
components:
  button-primary:
    backgroundColor: "{colors.text}"
    textColor: "{colors.ground}"
    rounded: "{rounded.control}"
    padding: "10px 18px"
  button-primary-hover:
    backgroundColor: "{colors.muted}"
    textColor: "{colors.ground}"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    rounded: "{rounded.control}"
    padding: "10px 18px"
  input:
    backgroundColor: "{colors.sidebar}"
    textColor: "{colors.text}"
    rounded: "{rounded.control}"
    padding: "10px 12px"
    height: "46px"
  composer:
    backgroundColor: "{colors.sidebar}"
    rounded: "{rounded.container}"
    padding: "17px 18px 10px"
  navigation-selected:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    padding: "10px 12px"
---

# Design System: Finanzas AI

## Overview

**Creative North Star: "Monochrome Dark"**

Monochrome Dark organiza una aplicación de trabajo y lectura en español. El texto ocupa el centro; superficies planas y diferencias de luminosidad separan navegación, conversación y controles.

La identidad confirmada usa únicamente negro, blanco y grises. La jerarquía depende de tipografía, espacio y estados explícitos; no de acentos cromáticos ni decoración.

**Key Characteristics:**
- Paleta cerrada de seis tonos.
- Manrope autoalojada para interfaz y prosa.
- Lectura centrada y controles discretos.
- Superficies planas; presión breve en controles.

## Colors

La paleta es neutra, sin acento cromático. Los tokens del frontmatter son normativos.

### Primary

- **Texto claro** (`text`): prosa, foco e inversión de la acción principal.

### Neutral

- **Fondo** (`ground`): lienzo principal y texto sobre acciones invertidas.
- **Navegación** (`sidebar`): historial, campos y compositor.
- **Superficie** (`surface`): mensaje del usuario, selección, avisos y controles secundarios.
- **Borde** (`border`): separadores y contornos discretos.
- **Texto secundario** (`muted`): ayudas, metadatos, placeholders y hover de la acción principal.

**The Monochrome Rule.** Usar los seis colores del frontmatter para la identidad; no añadir acentos cromáticos, neón ni gradientes decorativos.

## Typography

**Display Font / Body Font:** Manrope, autoalojada desde `/fonts/manrope.ttf`, con Arial y sans-serif como fallback. El archivo declara pesos variables de 200 a 800 y `font-display: swap`. La interfaz usa cifras tabulares.

### Hierarchy

- **Headline:** bienvenida; en móvil y hasta el breakpoint intermedio se reduce a 27 px.
- **Title:** autenticación; en móvil se reduce a 27 px.
- **Body:** interfaz general.
- **Reading:** respuesta extensa; en móvil usa 15 px y conserva interlineado 1.85. Los mensajes del usuario usan 15 px e interlineado 1.7.
- **Label:** etiquetas de formulario. Ayudas y metadatos usan tamaños de 11 a 13 px según el componente.
- **Código:** mono en bloques e inline. Los encabezados de respuesta usan 22, 19 y 17 px, con peso 650 e interlineado 1.4.

**The Reading Rule.** Reservar la tipografía monoespaciada para código; las fórmulas usan la representación matemática de KaTeX y MathML.

## Layout

El chat ocupa la altura dinámica de la ventana. En escritorio, el historial mide 264 px y puede contraerse a un rail de 64 px. La columna de lectura tiene un contenedor de 808 px con 24 px de padding lateral; el ancho útil y el compositor comparten 760 px. La cabecera mide 68 px.

Hasta 1100 px, el historial mide 236 px. Hasta 767 px, desaparece la sidebar y la navegación se abre en un diálogo de pantalla completa; la cabecera mide 60 px. La lectura tiene 20 px de margen interno y el compositor 12 px respecto al borde, con protección de safe area inferior. La autenticación limita el formulario a 370 px.

La conversación tiene scroll propio. El compositor y la fila de último mensaje quedan fuera de él. Tablas, fórmulas y código largos desbordan horizontalmente dentro de su propia región.

## Elevation & Depth

No hay sombras decorativas. El fondo, la navegación y las superficies se distinguen por luminosidad. Los diálogos usan un velo negro translúcido (`rgba(0,0,0,.7)`), tratamiento de superposición existente y no un séptimo color de identidad.

**The Flat Rule.** Separar superficies por luminosidad y bordes discretos, sin sombras decorativas.

## Shapes

Los controles y campos comparten esquinas suaves (8 px). El compositor y los diálogos usan 16 px; el compositor móvil se reduce a 14 px. Los contornos son de 1 px. La burbuja del usuario usa esquinas de 16 px con la inferior derecha de 4 px. El acceso al último mensaje tiene radio de 20 px. Estas variantes describen los componentes existentes, no una escala nueva.

## Components

### Buttons

La acción principal invierte texto y fondo; la secundaria usa superficie. Ambas tienen padding de 10 × 18 px, peso 600 y altura mínima de 44 px. Autenticación aumenta la altura a 46 px. El hover de la principal usa el gris secundario, limitado a dispositivos con hover y puntero fino. Deshabilitado usa superficie y texto secundario.

El foco visible tiene outline de 2 px en texto claro y offset de 4 px. En puntero fino, los controles previstos aplican transición de transform de 120 ms con `cubic-bezier(.23,1,.32,1)`; principal, secundaria, envío y sugerencias presionan a `scale(.98)`. No se animan mensajes ni tokens. El indicador de carga gira en 1 s. Reduced-motion elimina transiciones y animaciones y deja el indicador estático.

### Inputs / Fields

Los campos tienen fondo de navegación, borde discreto, radio de control y padding de 10 × 12 px. El foco usa el outline general. La búsqueda usa un contorno de 1 px en texto secundario al contener foco. El compositor usa cambio de borde con foco y textarea sin outline propio; crece hasta 200 px y luego desplaza internamente.

### Navigation

Las filas del historial usan texto secundario; la selección añade superficie y texto claro. Hover aclara el texto. El nombre se trunca a una línea. En móvil las filas y botones de navegación alcanzan una altura mínima de 44 px; el diálogo conserva búsqueda, historial y cuenta.

### Conversation / Containers

La respuesta del asistente se lee directamente sobre el fondo; el mensaje del usuario tiene superficie propia. Los bloques de código y las tablas tienen borde discreto y radios de 10 y 8 px respectivamente. Los avisos usan superficie, sin códigos cromáticos adicionales. La copia dispone de confirmación textual.

### Último mensaje

El botón ocupa una fila flex propia entre conversación y compositor, sin posición absoluta. Su margen inferior es de 10 px y su padding de 10 × 14 px. Vuelve al final con desplazamiento automático, sin transición de scroll.

## Do's and Don'ts

### Do:

- **Do** conservar la columna común de lectura y composición.
- **Do** mantener foco visible y respetar reduced-motion.
- **Do** dejar el acceso al último mensaje en una fila propia fuera del scroll del historial.
- **Do** permitir desplazamiento horizontal local en tablas, código y fórmulas extensas.

### Don't:

- **Don't** añadir colores fuera de la paleta de identidad.
- **Don't** usar mono para prosa o fórmulas.
- **Don't** introducir animación de entrada por mensaje, token o pulsación de teclado.
- **Don't** cubrir contenido con el control de último mensaje.
