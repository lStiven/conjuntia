# Hoja de ruta de diseño (web)

Qué mejorar en el diseño de la web, en lenguaje llano y en orden. Nace de la crítica de diseño del 2026-12-11 (puntaje **26/40**, «aceptable»). El detalle técnico de cada hallazgo vivía en un informe local que no se versiona; lo que importa de él está resumido en las tareas de abajo.

**Cómo se mantiene.** Cada vez que se termine, se cambie o se descarte una tarea del front, se actualiza este archivo en el mismo cambio: se marca la casilla, se anota la fecha y el PR, y se corrige el puntaje si hay una crítica nueva. Una tarea se marca hecha solo cuando su PR se fusionó con CI en verde. Aquí van decisiones y trabajo pendiente de diseño; el estado general del proyecto sigue en `ROADMAP.md`.

**Leyenda:** `[ ]` pendiente · `[~]` en curso · `[x]` hecha · `[-]` descartada (con motivo).

## Decisiones tomadas (2026-12-11)

- Se prioriza primero la **portada con sesión iniciada**.
- Las secciones aún no conectadas se **agrupan en «Próximamente»**, en un grupo cerrado por defecto. Esto afina la decisión del 2026-12-11 de mostrarlas atenuadas para las demos.
- Alcance: **por fases**, en el orden de abajo. Cada fase es un PR aparte.

## Fase 1 — La portada con sesión (prioridad actual)

Objetivo: que el residente y el administrador vean primero **lo que les toca hoy**, y que nunca duden de qué es real.

- [ ] **1.1 Separar lo real de lo de ejemplo.** Hoy hay hasta seis tarjetas de ejemplo mezcladas con las reales. Las reales van primero, bajo su título. Las de ejemplo van aparte, en un grupo «Vista previa» cerrado. Dónde: `web/src/features/residents/CommunityHomePage.tsx`.
- [ ] **1.2 Una tarjeta principal.** Una sola tarjeta elevada «Por resolver» (administración) o «Para ti hoy» (residente), con los números grandes y expandidos que ya trae el boceto MC·1, y una acción por fila. Hoy todas las tarjetas pesan igual.
- [ ] **1.3 Números grandes en las tarjetas.** Confirmar que las tarjetas de vista previa conservan el estilo de números del boceto (ancho 118–125 %) y restaurarlo si se perdió.
- [ ] **1.4 «Próximamente» en el menú.** Hay unas 11 entradas y solo 2 funcionan. Agrupar las no conectadas bajo «Próximamente», cerrado por defecto, y dejar primero las reales. Dónde: `web/src/features/residents/sections.ts` y `web/src/components/panel-nav/`.

## Fase 2 — El teléfono (residentes y porteros)

- [ ] **2.1 Menú en el celular.** (Pedido del autor, 2026-12-13: los ítems no deben irse arriba en una fila con scroll; es antinatural.) La leyenda que explica «Próximo» desaparece bajo 1040 px, y el menú es una fila con scroll arriba, lejos del pulgar. Propuesta: bajo 1040 px, **barra inferior** con las 4 entradas principales más «Más», que abre una **hoja inferior** con el resto y los grupos (incluida la leyenda de «Próximo», los controles de apariencia y «Cerrar sesión»), de modo que la cabecera quede en una sola línea. Se conserva el indicador deslizante, los objetivos táctiles de 44 px y el margen seguro inferior (`env(safe-area-inset-bottom)`). En escritorio no cambia. **Las 4 entradas fijas las escogió el agente a pedido del autor (2026-12-13).** Como el menú depende de los permisos, la regla es: «Inicio» siempre es la primera; las otras tres son las pantallas que ese papel usa **más seguido**, entre las que ya están conectadas; todo lo demás (configuración, lo poco frecuente y las vistas previas) va en «Más». Por papel: **administración del conjunto** = Inicio, Unidades, Residentes y Estado de cuenta (el trabajo diario; Roles y Reglas se configuran pocas veces y van en «Más»); **residente** = Inicio, Mi unidad, Bandeja y Mi estado de cuenta; **portería** = Inicio, Portería, y lo que tenga conectado. Si un papel tiene menos de 4 entradas conectadas, la barra muestra solo las que hay y «Más» solo aparece si queda algo por mostrar. Quien tiene más de lo habitual (por ejemplo Roles y Reglas) los encuentra en «Más», y un punto en «Más» avisa si la pantalla abierta está allí dentro. Pendiente: que el autor apruebe la maqueta HTML (con movimiento, en claro y oscuro) antes de tocar código. Cambia el patrón de navegación aprobado (`web/CLAUDE.md`), que se actualiza en el mismo cambio.
- [ ] **2.2 Entrar directo al último conjunto.** Quien tiene un solo conjunto debe tocar el selector en cada sesión. Añadir «Entrar al último conjunto», recordado en el dispositivo, que vuelve al selector si responde 404.
- [ ] **2.3 Mostrar la contraseña y ayuda en el login.** Botón mostrar/ocultar. Sin inventar un flujo de recuperación: una línea que diga a quién acudir.
- [ ] **2.4 Carga de archivos con vida (nada rígido).** Un componente único de carga para todas las pantallas que suban archivos. Todo cambio de estado va con transición; nada salta ni aparece de golpe. Con movimiento reducido, las transiciones quedan en color y opacidad, sin desplazamiento.
  - **Al arrastrar:** mientras un archivo va sobre la página, la zona de soltar se destaca (borde y fondo suaves). Cuando el archivo está **encima de la zona**, cambia claramente: color, borde continuo, un leve crecimiento del recuadro y el texto pasa a «Suéltalo aquí». Si el archivo no es válido (tipo o tamaño), la zona lo dice **antes** de soltar, con la forma y el color de error del sistema, no solo con color. Al salir sin soltar, vuelve a su estado con la misma transición.
  - **Al cargar (en el navegador):** la barra muestra cuánto tarda el archivo en **cargarse en el navegador**, antes de enviarse al backend (el envío es otro paso, posterior). Es una **barra de progreso real**: lee el archivo por partes y avanza con los bytes leídos sobre el total (`FileReader` con `progress`, o `file.stream()` contando bytes), nunca una animación falsa. Con porcentaje en texto y `role="progressbar"` con `aria-valuenow`. Muestra nombre y tamaño del archivo y un botón «Cancelar» que aborta la lectura. Varios archivos: una fila por archivo, cada una con su barra. En archivos pequeños la lectura es casi instantánea: la barra no se alarga a propósito, pero su ancho avanza con una transición suave para que se vea el recorrido.
  - **Al terminar:** un indicador de «listo» (una marca que se dibuja, la barra que se completa y se funde), anunciado en una región `aria-live`. Si falla: forma y color de error, el motivo en lenguaje llano y «Reintentar» sin volver a elegir el archivo.
  - **Sin arrastrar:** el mismo recuadro es un botón que abre el selector de archivos, con teclado y en el celular. Cada estado (reposo, arrastre válido, arrastre inválido, subiendo, listo, error) tiene su prueba.
  - **Alcance:** esta tarea llega hasta «archivo cargado y listo en el navegador»; no depende del backend. El envío real (con su propio progreso de red, que `fetch` no da y pediría `XMLHttpRequest` o equivalente) se diseña cuando exista el endpoint de subida. Maqueta HTML aprobada primero y validación en Chromium (`web/CLAUDE.md`).

- [ ] **2.5 Rediseño de la pantalla de Roles (pedido del autor, 2026-12-13).** Hoy está desordenada, sin armonía y no es intuitiva. Dónde: `web/src/features/roles/` (`RolesPage.tsx`, `roles.css`, `texts.ts`). Lo que hay que resolver:
  - **Armonía de las tarjetas.** Las tarjetas están desfasadas: distinto alto, bordes que no se alinean y ritmo de espacios distinto. Pasar a una rejilla con columnas coherentes, el mismo espaciado y el mismo radio en todas.
  - **Más intuitiva.** Que se entienda de un vistazo qué roles hay, quién los tiene y cuál es la acción principal («Asignar rol»). En el formulario hay un hueco grande y vacío entre «Persona registrada» y «Rol»; quitarlo, y ordenar los campos en el orden en que la persona piensa (a quién, qué rol, hasta cuándo).
  - **Tarjeta «Personas con rol».** El título es feo y poco jerárquico; el contador «1 vigente» pasa a ser una etiqueta junto al título. Las columnas se ven apretadas y montadas: «Desde» y «Hasta» se parten en tres líneas y «Asignado por» en dos. Fechas en una sola línea («11 dic 2026»), «Sin fecha de fin» abreviado, anchos de columna definidos, y la acción «Terminar» con menos peso visual. En pantallas angostas, la tabla pasa a filas en forma de tarjeta, no a una tabla comprimida.
  - **«Registrar personal» flotante.** Deja de ser una tarjeta fija con todos sus campos. Un botón abre una **tarjeta flotante** (panel lateral que se desliza en escritorio y hoja inferior en el celular), con foco atrapado, Escape para cerrar y el foco devuelto al botón. La pantalla queda solo con lo principal. La maqueta decide si «Asignar rol» también pasa a flotante o se queda a la vista.
  - **Movimiento que ya se acordó y no se ve.** Aplicar la lista de patrones de interacción de `web/CLAUDE.md` donde expliquen un estado: de esqueleto a contenido, la fila nueva que entra al asignar un rol, la fila que se cierra al terminar un rol (con «Deshacer» animado), la apertura y el cierre de la tarjeta flotante, el estado vacío animado y la pulsación de los botones. Siguen las reglas de movimiento: solo explica un estado, solo `transform` y `opacity` donde se pueda, interrumpible, y con movimiento reducido se conserva la información sin desplazamiento. Se revisa también qué patrones ya estaban en la pantalla y por qué no se notan.
  - **Proceso.** Maqueta HTML aprobada por el autor primero (en el look de la app, con movimiento, en claro y oscuro), luego código con `frontend-design` e Impeccable en línea, validación en Chromium a 1280 px y a 390 px, y pruebas de cada estado. Se actualiza `web/CLAUDE.md` en el mismo cambio. Va junto con 2.1: ambas deciden cómo se ve una pantalla del panel en el teléfono.

- [ ] **2.6 Skeletons del mismo tamaño y forma que lo que van a mostrar (pedido del autor, 2026-12-13).** Un skeleton que no se parece a lo que llega no sirve: al cargar el contenido, la pantalla salta. La carga debe ser **lo más parecida posible a lo que se va a mostrar**. Hoy `src/components/skeleton/` ofrece piezas genéricas (`Skeleton`, `SkeletonLines`, `SkeletonPage`, `SkeletonNav`) y las pantallas las usan en 14 archivos; hay que revisar cada una contra su contenido real.
  - **Mismo tamaño.** El skeleton de una tarjeta ocupa el alto y el ancho que tendrá la tarjeta ya cargada: el mismo relleno, el mismo radio, el mismo borde y el mismo número de filas o de bloques. Cuando el contenido cambia de alto según los datos (una lista), el skeleton usa un número de filas razonable y reserva ese espacio, sin que la página se mueva al llegar los datos.
  - **Misma forma.** Cada parte del skeleton imita la parte real: el título con el ancho de un título, el contador como una etiqueta pequeña, el avatar redondo, el botón con la forma del botón, las filas de tabla con las mismas columnas, y los campos del formulario con el alto de un campo. No un bloque gris genérico.
  - **Cómo hacerlo sin que se desfase.** El skeleton de cada tarjeta se escribe **junto a la tarjeta** (en la misma carpeta de la pantalla) y comparte con ella las mismas clases de tamaño, de modo que cambiar la tarjeta no deje el skeleton atrás. Una prueba compara que la estructura (número de filas y columnas) del skeleton coincide con la de la tarjeta cargada.
  - **Transición de salida.** El paso de skeleton a contenido se hace con una transición (el contenido aparece con un fundido, el skeleton se va), sin salto de maquetación. Se mide el desplazamiento acumulado del diseño (CLS) al cargar cada pantalla; el objetivo es cero.
  - **Empezar por Roles (2.5)**, que es la que se rediseña, y luego revisar el resto de las pantallas: Unidades, Residentes, detalle de unidad, Reglas, Estado de cuenta, selector de conjuntos y la portada. Se actualiza la regla de carga de `web/CLAUDE.md` (que hoy dice «placeholders in the shape of what is coming») para exigir mismo tamaño y misma forma.
  - **Proceso.** Capturas en Chromium del skeleton y del contenido cargado, una sobre otra, a 1280 px y a 390 px, para comprobar que coinciden.

- [ ] **2.7 Cabecera clara: pocos enlaces y quién eres (pedido del autor, 2026-12-13).** En una pantalla del panel conviven cuatro cosas que parecen enlaces y no se entiende cuál es cuál: «Inicio» (menú), «Altos de la colina» (una etiqueta que parece botón pero no lo es), «Tus conjuntos» (sube al selector de conjuntos) e «Inicio del conjunto» (la migaja de cada pantalla, que lleva al mismo sitio que «Inicio» del menú). Además la pantalla no dice **de quién es la vista**. Dónde: `CommunityShell.tsx`, `PanelFrame.tsx`, y los textos `back` de cada pantalla.
  - **Quitar lo repetido.** «Inicio del conjunto» desaparece donde ya está «Inicio» en el menú (en el celular, donde el menú pasa a la barra inferior, «Inicio» sigue ahí). Absorbe las tareas 4.2 y 4.3.
  - **Un solo selector de conjunto.** El nombre del conjunto y «Tus conjuntos» pasan a ser **un solo control**: el nombre del conjunto, con una flecha, abre la lista para cambiar de conjunto (o, si solo hay uno, no es un control). Deja de haber una etiqueta que parece botón y un enlace aparte.
  - **Decir quién eres.** Junto al conjunto, una línea con el papel con que entras, con las mismas palabras del inicio del conjunto: «Administración del conjunto» o «Administración de la plataforma» (para quien entra sin ser persona del conjunto). Hoy solo se sabe por el menú.
  - **Qué ve cada papel (dato del código, `sections.ts`).** El menú del conjunto lo decide el permiso: quien tiene `units.manage` ve Unidades, Residentes y Estado de cuenta; quien tiene `community.configure` ve Roles, Reglas y Avisos; Portería, Reservas, Solicitudes y Asambleas salen por sus permisos; el residente ve solo lo de su unidad (Mi unidad, Bandeja, y las vistas previas de sus asambleas y su estado de cuenta). La administración de la **plataforma** tiene su propio panel, aparte (`/plataforma`: Conjuntos y Crear conjunto), y entra a un conjunto solo para ayudar. Se escribe esta tabla de «quién ve qué» en el documento del módulo y se muestra una versión corta en la ayuda de la pantalla.
  - **Pendiente del autor.** Confirmar qué debe poder hacer la administración de la plataforma dentro de un conjunto (hoy entra con permisos propios, sin ser persona del conjunto): es una decisión de negocio y de seguridad, no un ajuste de diseño.
- [ ] **2.8 Temas con carácter propio (pedido del autor, 2026-12-13).** Las cuatro paletas (Señal, Petróleo, Grafito, Violeta) se parecen demasiado: cambian solo el acento y unos neutros casi iguales (los fondos del día son `#f1f2ee`, `#eef2f3`, `#f2f1ee` y `#f3f2f6`, y las tarjetas `#fbfbf9`, `#f9fbfb`, `#fbfaf8` y `#fcfbfe`). El único cambio que se nota de verdad es el de día a noche. Dónde: `src/styles/tokens.css` y `src/components/appearance/`.
  - **Contraste real entre temas.** Cada paleta con su propia personalidad: fondo y superficies con un tinte reconocible, un acento más marcado y un segundo color de apoyo para los chips y los indicadores, de modo que al cambiar de paleta la pantalla entera se vea distinta, no solo el botón principal. Los colores de estado (correcto, aviso, error) no cambian, como ya se decidió.
  - **Un selector que muestre la diferencia.** Hoy cada opción es un círculo del color del acento. Pasa a una miniatura de la pantalla (fondo, tarjeta, acento y texto) en día y en noche, para elegir viendo el resultado.
  - **Cambio animado.** Al cambiar de paleta o de tema, los colores hacen una transición suave en lugar de saltar (patrón «animated theme switching» de `web/CLAUDE.md`), y con movimiento reducido el cambio es inmediato.
  - **Accesibilidad.** Cada paleta cumple el contraste mínimo de 4,5:1 en sus dos modos (la tarea V.2 mide las 8 combinaciones), y los estados nunca se dicen solo con color.
  - **Proceso.** Maqueta HTML aprobada primero, con las cuatro paletas lado a lado en la misma pantalla, y se actualiza la regla «Four palettes … change only neutrals and the accent» de `web/CLAUDE.md` en el mismo cambio. También se mantiene sincronizado `public/appearance-boot.js` con `appearance.ts` (hay una prueba que lo exige).

## Fase 3 — Reglas del conjunto (que no se pierda trabajo)

- [ ] **3.1 No perder borradores.** Hoy, salir de la página o perder la sesión borra los cambios sin avisar. Avisar al salir con cambios pendientes, o guardarlos por conjunto en la sesión del navegador.
- [ ] **3.2 Rangos y errores claros.** Los campos numéricos no tienen mínimo, máximo ni paso. El error 422 no dice cuál es el rango. Repetir «Entre X y Y» en el error y poner los límites en el campo.
- [ ] **3.3 Rangos desde el contrato.** Los textos «Entre 15 y 60» están copiados a mano. Derivarlos de `openapi.json` o añadir una prueba que avise si se desfasan.
- [ ] **3.4 Menos campos a la vez.** Reglas muestra 13 campos en 5 grupos. Colapsar los grupos sin cambios, y limitar la barra de guardado a 3 cambios con «y N más».
- [ ] **3.5 Historial honesto.** El texto promete «con quién lo hizo» y la tabla muestra solo «Administración» o «Plataforma». Ajustar el texto, o pedir el nombre en la API (cambio de contrato).
- [ ] **3.6 Acomodo de la rejilla.** Dos columnas independientes como el mockup MC·5: Asambleas y Sorteos a la izquierda, Residentes, Portería y Coeficientes a la derecha.

## Fase 4 — Coherencia y pulido

- [ ] **4.1 Mismo ancho de títulos.** El título principal usa 112 %, 108 % y 92 % según la pantalla. Definir una variable para las pantallas públicas y otra para el panel.
- [ ] **4.2 Nombres repetidos.** «Tus conjuntos» es a la vez título, subtítulo y enlace. El enlace pasa a «Cambiar de conjunto». *(Movida a 2.7, 2026-12-13: allí el nombre del conjunto y el cambio de conjunto son un solo control.)*
- [ ] **4.3 Migaja sobrante.** «Inicio del conjunto» duplica «Inicio» del menú con otro nombre. Quitarla o igualarla. *(Movida a 2.7, 2026-12-13.)*
- [ ] **4.4 Color de errores.** Un valor rechazado por el servidor usa ámbar. Debe usar el rojo con octágono, como el resto del sistema de formas.
- [ ] **4.5 Tarjetas que se mueven sin ser clicables.** Hoy suben 6 px al pasar el cursor. Que solo suban las interactivas y 3 px, como el boceto.
- [ ] **4.6 Franja lateral del ítem activo del menú.** Es un patrón repetido; dejar el tinte y el peso del texto, o usar la franja solo con el foco del teclado.
- [ ] **4.7 Ayuda para términos.** «Poderes», «Coeficientes» y «Pases temporales» necesitan una línea que los explique.
- [ ] **4.8 Foco tras guardar.** Comprobar con lector de pantalla que se anuncia «Guardado» y mover el foco si no.

## Verificación pendiente (necesita navegador)

- [ ] **V.1** Revisar con capturas a 390×844 y a 1280×800: menú móvil, barra de guardado fija, scroll del historial.
- [ ] **V.2** Medir el contraste del texto atenuado del menú en las 8 combinaciones (4 paletas, día y noche). El límite es 4,5:1.
- [ ] **V.3** Comparar la implementación con los prototipos que no se leyeron: MC·2, MC·3 y las pantallas Unidades, Roles, Estado, Detalle y Administrador de MC·5.

Esta crítica no se pudo ver renderizada: el entorno no tiene Chrome instalado. Las tres tareas V se hacen cuando haya navegador.

## Historial

| Fecha | Qué pasó | Puntaje |
|---|---|---|
| 2026-12-11 | Primera crítica de diseño (26/40, 4 problemas graves, 13 menores, 6 de pulido). Se crea esta hoja. | 26/40 |
