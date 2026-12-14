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

Todo diseño y mockup nuevo se hace con Impeccable y sus referencias, partiendo de los diseños vigentes, y vive en la carpeta de artefactos «conjuntia» (decidido por el autor el 2026-12-11). El siguiente número libre es el 8.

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
