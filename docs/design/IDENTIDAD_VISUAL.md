# Identidad visual de Mi Conjunto

Colores, tipografía y movimiento de la aplicación web. Sale de la ronda 4 de «MC · 13 Diseño · Identidad visual», aprobada por el autor el 2026-12-28: escritorio «Horizonte» y celular «Corriente».

**Estado: construida; el autor aprobó el resultado en la aplicación el 2026-12-29.** El avance está en la fase 5 de [`HOJA_DE_RUTA_DISENO.md`](HOJA_DE_RUTA_DISENO.md). Los valores viven en `web/src/styles/tokens.css`: si este documento y el código no coinciden, manda el código con sus pruebas.

Los valores marcados con † no están en el mockup: se definieron el 2026-12-28 para cubrir lo que el mockup no dibuja (tablas, formularios, estados) y se midieron con los demás.

## Decisiones del autor

Del 2026-12-28:

1. **El color lo da la hora del día**, en escritorio y en celular. Las cuatro paletas (Señal, Petróleo, Grafito y Violeta) se retiran.
2. **La persona solo elige entre claro y oscuro.** Mientras no elija, también lo decide la hora: oscuro de noche y claro el resto del día. La preferencia del dispositivo deja de contar.
3. **El paisaje va en el inicio de cada papel, el ingreso y la portada pública.** Las demás pantallas usan los mismos colores sobre un fondo quieto.
4. **El menú no cambia de lugar:** menú lateral en escritorio y barra inferior con «Más» en celular, con el estilo nuevo. La barra superior del mockup no se construye.

Del 2026-12-29:

5. **El celular va primero.** Las tarjetas que se acumulan se deslizan hacia los lados en vez de apilarse, para desplazarse hacia abajo lo menos posible. El escritorio conserva su distribución.
6. **Todo lo que carga datos muestra un skeleton** con la forma y la cantidad de lo que va a llegar.

## Momentos del día

La hora es siempre la de Bogotá (`America/Bogota`), no la del dispositivo.

| Momento | Desde | Hasta | Modo si la persona no eligió |
|---|---|---|---|
| Amanecer | 5:00 a. m. | 11:00 a. m. | Claro |
| Mediodía | 11:01 a. m. | 3:00 p. m. | Claro |
| Atardecer | 3:01 p. m. | 6:00 p. m. | Claro |
| Noche | 6:01 p. m. | 4:59 a. m. | Oscuro |

- El momento y el modo son independientes: quien fija «Claro» ve de noche los colores de «Noche, claro». Son ocho combinaciones.
- La elección se guarda en el dispositivo y dura hasta que la persona la cambie. Una elección de claro u oscuro guardada antes de este cambio se respeta; «Sistema» y la paleta guardadas se ignoran.
- El momento se calcula antes del primer pintado, para que la página no aparezca con un color y salte a otro. Con la aplicación abierta se revisa cada minuto.
- La hora solo cambia la apariencia. Ningún texto, permiso ni dato depende de ella.

## Colores

### Modo claro

| Token | Uso | Amanecer | Mediodía | Atardecer | Noche |
|---|---|---|---|---|---|
| `--bg` † | Fondo quieto | `#f3eff8` | `#ebf5f6` | `#f8eee9` | `#edf0fa` |
| `--surface` | Tarjetas y menú | `#ffffff` | `#ffffff` | `#fffaf7` | `#ffffff` |
| `--raised` † | Paneles flotantes | `#ffffff` | `#ffffff` | `#ffffff` | `#ffffff` |
| `--line` | Separadores | `#e6e2ee` | `#dbe8ea` | `#eadfe2` | `#d9dff0` |
| `--line-soft` † | Separadores tenues | `#f0edf5` | `#e9f1f3` | `#f2e9ea` | `#e7ebf6` |
| `--ink` | Texto | `#2a2740` | `#12303f` | `#2b1e3c` | `#161e3c` |
| `--muted` | Texto secundario y borde de los campos | `#5d5873` | `#44616e` | `#66546c` | `#4b5575` |
| `--accent` | Acción principal, sección activa, foco | `#4c4690` | `#1a637a` | `#5b3f78` | `#2c3a78` |
| `--on-accent` | Texto sobre el acento | `#ffffff` | `#ffffff` | `#ffffff` | `#ffffff` |
| `--support` † | Títulos de grupo, etiqueta «Ejemplo», punto de «Más» | `#95405f` | `#2b6a54` | `#97431f` | `#7a5a12` |

### Modo oscuro

| Token | Amanecer | Mediodía | Atardecer | Noche |
|---|---|---|---|---|
| `--bg` | `#1e1b35` | `#0c2230` | `#1f1630` | `#101830` |
| `--surface` | `#2c2748` | `#15323f` | `#35213f` | `#232e57` |
| `--raised` † | `#353056` | `#1b3d4c` | `#40294b` | `#2b3766` |
| `--line` | `#453f68` | `#2b5060` | `#54385c` | `#3d4a78` |
| `--line-soft` † | `#383258` | `#224452` | `#452d4e` | `#303c68` |
| `--ink` | `#f3effb` | `#e9f5f8` | `#faeef5` | `#eef1fb` |
| `--muted` | `#c1bbdc` | `#a9c6d0` | `#d0b5cd` | `#b6c0de` |
| `--accent` | `#f3c3a8` | `#9fdce8` | `#f7b58f` | `#f2d199` |
| `--on-accent` | `#2a1520` | `#06232c` | `#33140c` | `#221a08` |
| `--support` | `#c9a9d6` | `#6fc3c0` | `#e09a8f` | `#8fa6f2` |

### Estados

Son los de hoy y no cambian con la hora. Cada uno conserva su forma (círculo, triángulo, octágono), porque un estado nunca se dice solo con color.

| Token | Claro | Oscuro |
|---|---|---|
| `--ok` | `#1f7a4d` | `#5fd39b` |
| `--warn` | `#8f5500` | `#f0b74f` |
| `--bad` | `#b3261e` | `#ff8f86` |

### Paisaje

El cielo es un degradado a 178° con tres paradas (0 %, 38 % y 62 %). Los cerros van del más lejano al más cercano.

| Momento y modo | Cielo | Cerros | Astro | Líneas |
|---|---|---|---|---|
| Amanecer, claro | `#c4d3ee` `#e9d8e8` `#fbe2d2` | `#cdbfda` `#a99fc8` `#7d78a6` | `#fff1df` | `#fff4ea` |
| Mediodía, claro | `#a6d2ee` `#d0e9f4` `#eef7f3` | `#bcdcd0` `#8fc1af` `#5e9986` | `#ffffff` | `#f4fffb` |
| Atardecer, claro | `#a79fcb` `#dfb0ba` `#f6cfac` | `#a988a9` `#7f6794` `#544a78` | `#ffe9c9` | `#ffd8bd` |
| Noche, claro | `#c3cdea` `#d5dcf1` `#e6eaf7` | `#a9b6dc` `#8594c4` `#6072a8` | `#ffffff` | `#f2f5ff` |
| Amanecer, oscuro | `#1e1b35` `#3a2f52` `#6b4a63` | `#4a3f68` `#372f55` `#262041` | `#ffd9b8` | `#c9a9d6` |
| Mediodía, oscuro | `#0c2230` `#15394a` `#27586a` | `#1f5152` `#173f42` `#0f2e33` | `#eaf8ff` | `#6fc3c0` |
| Atardecer, oscuro | `#1f1630` `#4a2a47` `#8a4a50` | `#5a3450` `#42273f` `#2b1a2f` | `#ffb48a` | `#e09a8f` |
| Noche, oscuro | `#101830` `#1f2b52` `#434e7e` | `#2a3560` `#1d2649` `#131b38` | `#eef0ff` | `#8fa6f2` |

Las ventanas de los edificios se encienden en `#ffd98a`: algunas al atardecer y todas de noche. Las estrellas salen solo en «Noche, oscuro».

En celular no hay cerros ni astro. El fondo es la primera parada del cielo, con un resplandor arriba a la derecha y dos familias de líneas:

| Momento | Dibujo | Resplandor (claro / oscuro) | Líneas (claro) | Líneas (oscuro) |
|---|---|---|---|---|
| Amanecer | Cerros | `#fbe2d2` / `#3a2f52` | `#4c4690` `#7d78a6` | `#f3c3a8` `#c9a9d6` |
| Mediodía | Río | `#eef7f3` / `#15394a` | `#1a637a` `#5e9986` | `#9fdce8` `#6fc3c0` |
| Atardecer | Viento | `#f6cfac` / `#4a2a47` | `#5b3f78` `#544a78` | `#f7b58f` `#e09a8f` |
| Noche | Luna | `#e6eaf7` / `#1f2b52` | `#2c3a78` `#6072a8` | `#f2d199` `#8fa6f2` |

### Contraste

Medido el 2026-12-28 con la fórmula de WCAG 2.2. El mínimo del proyecto es 4,5:1.

- Sobre `--bg`, `--surface` y `--raised`, todos los textos cumplen en las ocho combinaciones: texto 10,1 o más, secundario 5,9, acento 6,0, apoyo 4,8 y estados 4,6. El texto sobre el acento llega a 6,7 o más.
- **Directo sobre el cielo solo va `--ink`** (5,8 o más). El texto secundario baja a 2,8 al atardecer y los colores de estado a 2,1, así que van siempre dentro de una tarjeta.
- **Sobre los cerros no va ningún texto.** En «Atardecer, claro» hasta `--ink` baja a 1,9.
- `--line` no alcanza 3:1 y solo separa. El borde de un campo o de un botón sin relleno usa `--muted`.

## Tipografía

**Onest**, variable en peso, con licencia OFL. La sirve la propia aplicación desde `@fontsource-variable/onest`, sin Google Fonts. Reemplaza a Archivo.

Onest no tiene eje de ancho. Los `font-stretch` actuales (de 92 % a 125 %) se eliminan y la jerarquía queda en el tamaño y el peso.

| Papel | Escritorio | Celular | Peso | Interlineado | Espaciado |
|---|---|---|---|---|---|
| Título sobre el paisaje | 46 a 76 px, según el ancho | 26 a 32 px, según el ancho | 500 | 1,02 | −0,04 em |
| Título de pantalla de trabajo † | 28 a 34 px, según el ancho | 24 px | 600 | 1,15 | −0,03 em |
| Cifra principal | 56 px | 30 px | 500 en escritorio, 600 en celular | 1 | −0,04 em |
| Título de tarjeta o fila | 18 px | 16 px | 600 | 1,3 | 0 |
| Marca | 18 px | 18 px | 650 | 1,5 | −0,02 em |
| Texto | 16 px | 16 px | 400 | 1,5 | 0 |
| Texto secundario | 15 px | 15 px | 400 | 1,5 | 0 |
| Botón | 16 px | 16 px | 600 | 1,5 | 0 |
| Menú y opciones | 16 px | 14 px | 550 | 1,5 | 0 |
| Tabla † | 15 px | 15 px | 400; encabezado 600 | 1,45 | 0 |

- En celular los títulos son más pequeños que en el mockup, para que el contenido aparezca antes (2026-12-29).
- Los tamaños se escriben en `rem`, para que respeten el tamaño de letra del navegador. Ningún texto baja de 13 px.
- Los coeficientes, las fechas y las horas en columna usan cifras tabulares (`font-variant-numeric: tabular-nums`).
- Los títulos se equilibran con `text-wrap: balance` y los párrafos no pasan de unas 60 letras por línea.

## Forma

| Elemento | Escritorio | Celular |
|---|---|---|
| Radio de tarjeta | 26 px | 20 px |
| Radio de botón, campo e indicador | 14 px | 14 px |
| Radio de grupo de opciones y barra inferior | 16 px | 18 px |
| Relleno de tarjeta | 26 px | 16 px por 18 px |
| Separación entre tarjetas | 14 px | 10 px |

- Las tarjetas sobre el paisaje llevan la sombra `0 24px 50px -34px rgb(20 20 60 / 0.5)`. Las del fondo quieto se distinguen por su color y no llevan sombra, salvo los paneles flotantes. †
- Todo control mide al menos 44 px de alto. El foco es un contorno de 3 px en `--accent`, separado 3 px.

## Distribución

| Ancho | Qué cambia |
|---|---|
| Hasta 700 px (celular) | Las tarjetas agrupadas se deslizan hacia los lados |
| Hasta 1039 px | Barra inferior en vez de menú lateral |
| Desde 1040 px | Menú lateral y pantallas en columnas |
| Desde 1600 px | El título sobre el paisaje tiene más ancho |

### Tarjetas que se deslizan (celular)

- **Tarjetas que se leen una tras otra** (inicios y portada pública): se asoma el borde de la siguiente y debajo hay un punto por tarjeta.
- **Partes de una pantalla de trabajo** (unidades, residentes, reglas, estado de cuenta, mi unidad, visitantes): arriba va el nombre de cada parte, como pestañas.
- Cada tarjeta se alcanza deslizando o con un toque. Nada se mueve solo.
- Una lista larga de unidades se muestra por páginas, con dos flechas para pasarlas, para que la pantalla no crezca con el conjunto (autor, 2026-12-30). Las demás listas y tablas largas se desplazan hacia abajo.

### Escritorio

- El contenido va centrado y ocupa el 88 % del ancho de la ventana, entre 1320 y 2000 px. En ventanas más angostas ocupa todo el ancho.
- Puerta: dos columnas de la misma altura. Paquetes y Minuta: la lista a la izquierda y los controles a la derecha. Los formularios de portería van centrados, de unos 640 px.

### Puerta en celular

- Los botones ocupan el espacio libre, para que no quede un hueco en el medio.
- Con menos de 820 px de alto, la portería elegida va junto al título, se ve solo el último movimiento y los botones son más bajos.
- Al cambiar entre «Entrada» y «Salida», ningún cuadro cambia de tamaño.

## Carga

- **Todas las pantallas y tarjetas que esperan datos muestran un skeleton.** Nunca un texto suelto ni una tarjeta vacía.
- **Misma forma y misma cantidad.** El skeleton usa las clases del contenido real, también las tarjetas deslizables y las pestañas del celular.
- **Inicio.** El dispositivo recuerda cuántas tarjetas mostró cada conjunto la última vez y el skeleton dibuja esas mismas. La primera vez dibuja una. Se guarda solo el tipo y el número, nunca lo que decían.
- **Respuesta rápida.** El skeleton espera 0,15 s antes de aparecer.
- **Al recargar con sesión iniciada**, mientras vuelve la sesión se ve el símbolo de la marca en vez de una página en blanco.

## Movimiento

El movimiento de la interfaz explica un cambio de estado. El del paisaje es ambiental y vive solo donde hay paisaje.

**Curvas:** `--ease: cubic-bezier(0.16, 1, 0.3, 1)` para lo que responde a la persona y `--ease-soft: cubic-bezier(0.45, 0, 0.2, 1)` para la luz y el color.

| Qué | Duración | Curva |
|---|---|---|
| Pulsar un botón (escala 0,96) | 0,25 s | `--ease` |
| Indicador de la sección activa | 0,55 s | `--ease` |
| Abrir o cerrar una fila | 0,5 s | `--ease` |
| Tarjeta que crece al abrirse | 0,8 s | `--ease` |
| Cambio de pantalla: sale | 0,2 s | lineal |
| Cambio de pantalla: entra (sube 22 px) | 0,7 s, con 0,12 s de espera | `--ease` |
| Barra de medida | 1,1 s | `--ease` |
| Skeleton: aparece | 0,3 s, con 0,15 s de espera | `--ease-soft` |
| Contenido que reemplaza al skeleton | 0,4 s | `--ease-soft` |
| Texto que cambia dentro de una tarjeta | 0,3 s | `--ease-soft` |
| Altura al pasar de una pestaña a otra (celular) | 0,35 s | `--ease` |
| Colores al cambiar la hora o el modo | 0,9 s | `--ease-soft` |
| Cielo | 1,2 s | `--ease-soft` |
| Astro | 1,8 s | `--ease-soft` |
| Líneas de los cerros | ciclos de 44, 60 y 80 s | lineal |
| Halo del astro | ciclos de 150 y 210 s | lineal |
| Líneas del celular | ciclos de 48 y 70 s; luna, 120 s | lineal |

- **Movimiento reducido:** con `prefers-reduced-motion: reduce`, el paisaje queda quieto y los cambios son inmediatos. Se conserva toda la información.
- **Pausa:** el paisaje lleva un botón, «Pausar movimiento» o «Reanudar movimiento», recordado en el dispositivo. WCAG 2.2 (criterio 2.2.2) lo exige porque el movimiento empieza solo y dura más de cinco segundos. No está en el mockup. †
- **Nada bloquea:** toda animación se puede interrumpir y ninguna retrasa una acción.
- **Costo:** los ciclos solo mueven `transform`. El dibujo que no se ve queda en pausa, también con la pestaña oculta. Sin librerías de animación.
- **Lectores de pantalla:** el paisaje es decorativo y va con `aria-hidden`. El cambio de hora no se anuncia.

## Dónde se aplica

| Pantallas | Fondo |
|---|---|
| Portada pública, ingreso y activación de la cuenta | Paisaje |
| Inicio de administración, residente y portería, y panel de la plataforma | Paisaje |
| Listas, tablas, formularios, reglas, roles, estado de cuenta y asambleas | Quieto |
| Portería al trabajar: puerta, paquetes y minuta | Quieto |

El mockup solo dibujaba el inicio de la administración. Los demás inicios, la portada pública, el ingreso y las pantallas de trabajo se construyeron con estas mismas reglas y el autor los aprobó en la aplicación.

Los mockups ya aprobados (MC · 5 a MC · 9, MC · 11 y MC · 12) siguen mandando en contenido, orden e interacción. Este documento reemplaza sus colores, su tipografía y sus duraciones.

El control «Prueba la hora» del mockup es solo para revisar el diseño y no llega a producción. En desarrollo está dentro de «Ver como» (`web/src/features/view-as`).
