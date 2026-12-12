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

- [ ] **2.1 Menú en el celular.** La leyenda que explica «Próximo» desaparece bajo 1040 px, y el menú es una fila con scroll arriba, lejos del pulgar. Mostrar la leyenda, avisar que hay más a los lados, y valorar una barra inferior o una hoja «Menú». **Ojo:** cambia el patrón de navegación aprobado, así que lo decide el autor (`web/CLAUDE.md`).
- [ ] **2.2 Entrar directo al último conjunto.** Quien tiene un solo conjunto debe tocar el selector en cada sesión. Añadir «Entrar al último conjunto», recordado en el dispositivo, que vuelve al selector si responde 404.
- [ ] **2.3 Mostrar la contraseña y ayuda en el login.** Botón mostrar/ocultar. Sin inventar un flujo de recuperación: una línea que diga a quién acudir.

## Fase 3 — Reglas del conjunto (que no se pierda trabajo)

- [ ] **3.1 No perder borradores.** Hoy, salir de la página o perder la sesión borra los cambios sin avisar. Avisar al salir con cambios pendientes, o guardarlos por conjunto en la sesión del navegador.
- [ ] **3.2 Rangos y errores claros.** Los campos numéricos no tienen mínimo, máximo ni paso. El error 422 no dice cuál es el rango. Repetir «Entre X y Y» en el error y poner los límites en el campo.
- [ ] **3.3 Rangos desde el contrato.** Los textos «Entre 15 y 60» están copiados a mano. Derivarlos de `openapi.json` o añadir una prueba que avise si se desfasan.
- [ ] **3.4 Menos campos a la vez.** Reglas muestra 13 campos en 5 grupos. Colapsar los grupos sin cambios, y limitar la barra de guardado a 3 cambios con «y N más».
- [ ] **3.5 Historial honesto.** El texto promete «con quién lo hizo» y la tabla muestra solo «Administración» o «Plataforma». Ajustar el texto, o pedir el nombre en la API (cambio de contrato).
- [ ] **3.6 Acomodo de la rejilla.** Dos columnas independientes como el mockup MC·5: Asambleas y Sorteos a la izquierda, Residentes, Portería y Coeficientes a la derecha.

## Fase 4 — Coherencia y pulido

- [ ] **4.1 Mismo ancho de títulos.** El título principal usa 112 %, 108 % y 92 % según la pantalla. Definir una variable para las pantallas públicas y otra para el panel.
- [ ] **4.2 Nombres repetidos.** «Tus conjuntos» es a la vez título, subtítulo y enlace. El enlace pasa a «Cambiar de conjunto».
- [ ] **4.3 Migaja sobrante.** «Inicio del conjunto» duplica «Inicio» del menú con otro nombre. Quitarla o igualarla.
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
