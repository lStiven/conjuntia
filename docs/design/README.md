# Diseño de Mi Conjunto: índice

Este archivo es el único índice de los artefactos de diseño del front. Si un artefacto no está aquí, no es una referencia vigente. Las reglas de negocio no se definen aquí: viven en el documento del proyecto y en el `CLAUDE.md` de cada módulo. Los tokens de diseño en código están en `web/src/styles/`. Como dice `web/CLAUDE.md`, un mockup es un boceto, no un contrato.

## Convención de nombres

Todo artefacto del producto se llama `MC · <n> <Tipo> · <Nombre>`.

| Tipo | Qué contiene |
|---|---|
| **Docs** | Documento de texto: enunciado, decisiones. |
| **Boceto** | Exploración de una idea. No obliga a nada. |
| **Diseño** | Lienzo con pantallas aprobadas o por aprobar. |
| **Mockup** | Pantallas de una fase del front, en revisión hasta que se apruebe. |
| **Código** | Página HTML funcional usada como referencia visual. |
| **Evidencia** | Capturas de la aplicación real ya implementada. |

Todo diseño y mockup nuevo se hace con Impeccable y sus referencias, partiendo de los diseños vigentes, y vive en la carpeta de artefactos «conjuntia» (decidido por el autor el 2026-12-11). El siguiente número libre es el 16.

El número ordena la lista. El estado va entre paréntesis en el título solo mientras no está cerrado (por ejemplo, `(en revisión)`).

## Artefactos vigentes

| Título | Qué es | Estado |
|---|---|---|
| MC · 0 Docs · Enunciado del proyecto | Enunciado original del proyecto. | Referencia |
| MC · 1 Boceto · Panel interno | Panel con menú lateral. Muestra "Para ti hoy" (residente), "Por resolver" (administrador), Unidades con total de coeficientes, Reglas del conjunto e historial. Datos ficticios. | Boceto base; las pantallas se construyen a medida que existe su endpoint |
| MC · 2 Diseño · Portada y acceso (lienzo) | Pantallas de la portada pública y del acceso. | Implementado |
| MC · 3 Código · Portada (HTML) | La portada como página HTML. | Implementado |
| MC · 4 Evidencia · Login y portada implementados | 10 capturas de la app real: login (normal, 401, 429, sin conexión) y portada (escritorio, celular, noche). | Evidencia |
| MC · 5 Mockup · Fase 1 | Siete pantallas: 1.0 crear conjunto, 1.0 primer administrador, 1.1 unidades y carga CSV, 1.2 personas de la unidad, 1.3 roles y permisos, 1.4 estado de cuenta, 1.5 reglas del conjunto. | Aprobado por el autor el 2026-12-11; se implementa pantalla a pantalla cuando existe su endpoint |
| MC · 6 Mockup · Reglas (lectura y edición) | Rediseño interactivo de la pantalla 1.5: las reglas se leen primero, cada fila se abre con "Editar" (− / + para enteros), los cambios se ven antes → ahora en la fila y en una columna de pendientes, un solo guardado y movimiento que explica cada cambio. Reemplaza la interacción de 1.5 en el mockup de Fase 1. | Aprobado por el autor el 2026-12-11 |
| MC · 7 Mockup · Etapa 2 · Mi unidad | Lo que ve un residente desde el celular: 2.1 Mi unidad (propietaria con dos unidades, arrendataria y miembro del hogar), 2.1b Personas de la unidad (agregar hogar, registrar arrendatario, extender, no renovar o mover las fechas del contrato, retirar), 2.2 Visitantes (código de un día y pase temporal, usado, anular), 2.3 Paquetes y movimientos (con carga, vacío y error), 2.4 Bandeja como vista previa y la versión de escritorio. Incluye un prototipo navegable. | Aprobado por el autor el 2026-12-14; se implementa pantalla a pantalla. Decisiones del 2026-12-14: el QR se dibuja en el navegador con una librería pequeña y el código escrito queda como respaldo (aprobado por el autor); la barra inferior del celular se adopta para residentes (decidida por el agente, ver `web/ROADMAP.md`) |
| MC · 8 Mockup · Fase 2 de diseño (carga, roles, cabecera) | Tareas 2.4 (carga de archivos y sus seis estados), 2.5 (Roles, escritorio y celular; reemplaza la pantalla 1.3 del mockup de Fase 1) y 2.7 (cabecera, escritorio y celular) de `HOJA_DE_RUTA_DISENO.md`. | Aprobado por el autor el 2026-12-14; construido en `web/` (PR #59 y #60) |
| MC · 9 Mockup · Resumen del administrador | Inicio de quien administra: «Por resolver» con datos reales (coeficientes, personas sin cuenta, roles que terminan), sin pendientes, conjunto nuevo con sus tres pasos, celular y menú con «Próximamente» cerrado. Tareas 1.1 a 1.4 de `HOJA_DE_RUTA_DISENO.md`. Reemplaza el «Por resolver» del boceto MC · 1. | Aprobado por el autor el 2026-12-23; construido en `web/` (PR #62). Tres decisiones: los roles se avisan 7 días antes; «Unidades al día» sigue como tarjeta de ejemplo (sin endpoint de cifras); el inicio del residente («Para ti hoy») queda para la etapa 2 |
| MC · 10 Mockup · Inicio del residente (en revisión) | «Para ti hoy»: una tarjeta con lo que pide una acción (paquetes por recoger, arriendo por renovar, pendientes abiertos), los visitantes de hoy aparte, sin nada pendiente, miembro del hogar, una parte que no se pudo leer, noche y escritorio. Tarea 1.2 de `HOJA_DE_RUTA_DISENO.md`. | En revisión desde el 2026-12-23; no se construye hasta que el autor lo apruebe |
| MC · 11 Mockup · Etapa 3 · Portería | Lo que usa el portero desde el celular: 3.2 Puerta (escanear, documento opcional, puede entrar, rechazo, sin conexión, entrada por citófono, residentes y salidas), 3.3 Paquetes (recibir y entregar), 3.4 Minuta (por día y por documento) y la versión de noche; y en escritorio, para la administración, 3.1 Porterías y 3.5 Borrado de datos. Navegable. | Aprobado por el autor el 2026-12-23; se implementa pantalla a pantalla. Dos decisiones: el portero ve quién puede autorizar por citófono (sí o no) y el documento al escanear es opcional |
| MC · 12 Mockup · Etapa 4 · Asambleas | La asamblea de punta a punta. Administración, en escritorio y celular: convocar y cancelar, abrir, asistencia y quórum, preguntas, resultados, cierre y acta. Propietario o apoderado, desde el celular: sus asambleas, poderes, registrar asistencia con el código, votar y ver el resultado. Con «Mi código de apoderado» en el menú Más, los estados de error, la versión de noche y una tabla que une cada acción con su endpoint o con lo que falta en el backend. Navegable. | Aprobado por el autor el 2026-12-28, con sus decisiones aplicadas (ver la etapa 4 de `web/ROADMAP.md`); se implementa pantalla a pantalla cuando existe su endpoint |
| MC · 13 Diseño · Identidad visual (en revisión) | Colores según la hora del día, tipografía, paisaje y movimiento, en escritorio y celular. Vale la ronda 4: escritorio «Horizonte» y celular «Corriente». Antes se llamaba MC · 12; se renumeró el 2026-12-28 porque el 12 es Asambleas. | Ronda 4 aprobada por el autor el 2026-12-28; el resultado en la aplicación, el 2026-12-29. Las reglas vigentes están en [`IDENTIDAD_VISUAL.md`](IDENTIDAD_VISUAL.md), que reemplaza los colores, la tipografía y las duraciones de los mockups anteriores. Falta quitar «(en revisión)» del título del artefacto |
| MC · 14 Mockup · Buscador de unidades (en revisión) | Buscar una unidad y ver su ficha. Una sola pieza para encontrar una unidad: un campo que acepta torre y número en cualquier orden, las torres del conjunto, los apartamentos en fichas y un paginador. En Unidades reemplaza la tabla larga; el coeficiente se ve al abrir la unidad; en Inicio, Residentes y Estado de cuenta reemplaza los dos campos de texto y en el celular se abre a pantalla completa. La ficha muestra si la unidad está al día, sus personas (las acciones de cada una se abren al tocarla) y el coeficiente aparte. Celular, escritorio, noche y conjunto sin torres. Navegable. | Aprobado por el autor el 2026-12-30. Tres diferencias en la app: la lista desplegable del escritorio no tiene «Cerrar» (se cierra con Escape, al tocar fuera o al salir de ella), Enter abre una unidad solo cuando no hay duda de cuál es, y al volver de una ficha la lista empieza en la primera página. Construido en `web/` (PR #102) |
| MC · 15 Mockup · Carga con un archivo (en revisión) | Registrar o cerrar pendientes, crear unidades o cambiar coeficientes con un archivo CSV. Una sola tarjeta: qué hacer, plantilla, archivo, revisar lo leído y enviar. Con errores por fila, resultado, celular, escritorio y noche. Navegable. Reemplaza las tarjetas de carga de MC · 5 y la forma del recuadro de la 2.4 de MC · 8. La app convierte los archivos con punto y coma (autor, 2026-12-30). | Aprobado por el autor el 2026-12-30; construido en `web/`, sin fusionar (#100) |

## Mockups que faltan (revisado el 2026-12-27)

| Etapa de `web/ROADMAP.md` | Qué falta | Cuándo se necesita |
|---|---|---|
| 5 a 7. Sorteo, reservas y solicitudes | Todo; solo hay ideas en el boceto MC · 1. | Cuando esté aprobado el diseño de M12, M13 y M14 |

Los enlaces no se guardan aquí porque los artefactos son privados y su dirección puede cambiar. Se buscan por el título exacto.

## Estados

- **Boceto**: idea sin compromiso.
- **En revisión**: el autor está iterando con comentarios.
- **Aprobado**: el autor lo aprobó explícitamente; se puede implementar.
- **Implementado**: existe en `web/` y tiene su evidencia.
- **Archivado**: sustituido; se conserva sin usarse como referencia.

Una pantalla solo se implementa cuando su estado es **Aprobado**.

## Regla de oro

Cada pantalla tiene un solo artefacto vigente. Si se rehace, el anterior pasa a **Archivado** y se anota aquí qué lo reemplazó.

## Fuera de este índice

- El artefacto "Notificaciones: demo y producción" describe una arquitectura en Go y Postgres 16, que no coincide con este proyecto. No es referencia de Mi Conjunto hasta que el autor confirme lo contrario.
- Documentos personales (CV, planes) no pertenecen a este índice.
