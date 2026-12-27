# Roadmap del frontend

Qué pantalla sigue, en qué orden y qué necesita para hacerse. Está pensado para que el autor vea el producto crecer etapa por etapa, lo pruebe y diga qué le gusta y qué no antes de seguir.

- El estado de los hitos del backend está en [`ROADMAP.md`](../ROADMAP.md). Las reglas técnicas del front, en [`web/CLAUDE.md`](CLAUDE.md). Los diseños y su estado, en [`docs/design/README.md`](../docs/design/README.md).
- Una casilla se marca solo cuando su PR está fusionada con CI en verde. Este archivo describe un plan: lo que no está marcado no existe todavía.

## Cómo se avanza

1. **Diseño.** Cada etapa empieza con su mockup. El autor lo aprueba y queda marcado en `docs/design/README.md`; sin eso, la pantalla real no se construye (mientras tanto el menú muestra una vista previa con datos de ejemplo).
2. **Una pantalla por PR.** Cada pantalla llega en su propia rama, con `just web-check` en verde y revisada antes de pedir la fusión.
3. **Validación del autor.** Cada PR trae los pasos para verla con `just api-dev` y `just web-dev`. El autor la prueba y comenta en el chat; los ajustes entran en la misma PR antes de fusionarla.
4. **Cierre de etapa.** Al terminar una etapa, se hace un recorrido completo de punta a punta (el "guion de demostración" de cada etapa) y se anota aquí lo que quedó para después.

Una pantalla solo llama endpoints que ya están en `openapi.json`. Si le falta uno, la dependencia se anota abajo y la pantalla espera o se hace sin esa parte.

## Resumen

| Etapa                     | Qué se ve                                                                          | Diseño                   | Backend                 |
| ------------------------- | ---------------------------------------------------------------------------------- | ------------------------ | ----------------------- |
| 0. Base                   | Portada, ingreso, activación, panel con vistas previas, plataforma, Unidades       | Aprobado                 | Listo                   |
| 1. Configurar un conjunto | El administrador deja el conjunto listo: reglas, personas, roles, estado de cuenta | Aprobado (Mockup Fase 1) | Cerrada (2026-12-23)    |
| 2. Mi unidad (residente)  | Lo que ve un propietario o arrendatario de su unidad                               | Aprobado (MC 7)          | Cerrada (2026-12-23)    |
| 3. Portería               | El portero registra entradas, salidas y paquetes desde el celular                  | Aprobado (MC 11)         | Cerrada (2026-12-27)    |
| 4. Asambleas              | Convocar, asistencia, poderes, votación, resultados y acta                         | En revisión (MC 12)      | Listo (M11), con huecos |
| 5. Sorteo de parqueaderos | Inscripción, sorteo verificable y resultado                                        | Falta mockup             | Pendiente (M12)         |
| 6. Reservas               | Zonas comunes, solicitudes y aprobación                                            | Falta mockup             | Pendiente (M13)         |
| 7. Solicitudes            | Daños, ruido, mantenimiento y su seguimiento                                       | Falta mockup             | Pendiente (M14)         |
| Transversal               | Plataforma, cuenta, avisos, app instalable                                         | Según el caso            | Varios huecos           |

El orden sigue el uso real: primero se configura el conjunto (sin unidades ni personas no hay nada más que probar), después lo que el residente genera (un QR de visitante) y luego lo que la portería valida con eso. Asambleas va después porque usa personas, coeficientes y estado de cuenta ya cargados. Las etapas 5 a 7 esperan a su hito del backend.

**Orden aprobado por el autor (2026-12-22):** primero el Resumen del administrador y el cierre de la etapa 1, después la etapa 2 (Mi unidad), antes de construir M12. Mientras tanto se escribe el diseño de M12 y M13 y se prepara el mockup de Portería.

## Etapa 0. Base (hecha)

- [x] Portada pública con la tabla "Lo que ya funciona"
- [x] Ingreso, renovación de sesión, cierre de sesión y activación de invitación (`/activate`)
- [x] Selector de conjuntos (`/inicio`) y marco del panel con el menú por permisos
- [x] Vistas previas con datos de ejemplo para las secciones sin conectar, y carga con skeletons
- [x] Plataforma: crear conjunto y su primer administrador (pantalla 1.0)
- [x] Plataforma: lista de conjuntos
- [x] Unidades: listado, total de coeficientes contra 100 % y carga por CSV (pantalla 1.1)

## Etapa 1. Configurar un conjunto

**Qué se valida:** que un administrador puede dejar un conjunto listo para operar sin ayuda.

**Guion de demostración:** crear un conjunto, asignarse como administrador, cargar unidades por CSV, ajustar las reglas, registrar propietarios y arrendatarios de una unidad, crear el rol de portero y asignarlo, y cargar un ítem pendiente en el estado de cuenta.

| Orden | Pantalla                                                                                                               | Endpoints                                                                                                                                                    | Dependencia del backend                                                                                                                                                                                     |
| ----- | ---------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1     | **1.5 Reglas del conjunto** con su historial de cambios                                                                | `GET`, `PATCH /rules`, `GET /rules/changes`                                                                                                                  | Ninguna                                                                                                                                                                                                     |
| 2     | **1.2 Personas de la unidad**: propietarios, arrendatarios, hogar, fin y renovación de contrato, reenvío de invitación | `GET /units/{id}/relations`; `POST` en `owners`, `tenants`, `household`, `close`, `lease-end`, `not-renewing`, `lease-dates`; `POST /people/{id}/invitation` | Ninguna. `GET /people` lista a los adultos (con `community.configure`). Registrar arrendatarios y cambiar las fechas de su contrato es del propietario, no del administrador: esa parte espera a la etapa 2 |
| 3     | **1.3 Roles y permisos**: roles, asignaciones y personal (portero, etc.)                                               | `GET`, `POST /roles`; `GET`, `POST /role-assignments`; `POST /role-assignments/{id}/end`; `POST /staff`; `POST /administrators`                              | Ninguna. Un rol creado se edita con historial (`PATCH /roles/{id}`, `GET /roles/{id}/changes`); no hay endpoint para borrarlo, y no hace falta: se conserva                                                 |
| 4     | **1.4 Estado de cuenta**: ítems por unidad, carga por CSV y cierre                                                     | `/account-status/units/{id}/items`, `/standing`, `/items`, `/items/close`, `/items/{id}/close`                                                               | No hay un listado de las unidades con pendientes: se busca por unidad                                                                                                                                       |
| 5     | **Resumen del administrador** con tarjetas reales donde haya dato                                                      | Los anteriores                                                                                                                                               | No hay endpoint de cifras agregadas: las tarjetas sin dato siguen como "Ejemplo"                                                                                                                            |

Las pantallas 1.2 a 1.5 se construyen sobre el Mockup Fase 1 aprobado. Al cerrar cada una se borra su vista previa en el mismo cambio.

**Estado (2026-12-23):**

- [x] 1.5 Reglas del conjunto
- [x] 1.2 Personas de la unidad (lo que hace la administración)
- [x] 1.3 Roles y permisos
- [x] 1.4 Estado de cuenta
- [x] Resumen del administrador (PR #62, 2026-12-23, mockup MC · 9), junto con el detalle de cada pendiente en Estado de cuenta (cuándo y quién lo registró y lo cerró)
- [x] Recorrido completo del guion de demostración (PR #63, 2026-12-23), en Chromium contra el backend real. El arrendatario lo registra el propietario, con la pantalla de la etapa 2. Encontró un texto engañoso en Roles, corregido en el mismo PR: a quien se acaba de invitar no se le puede asignar un rol hasta que active su cuenta.

**Etapa cerrada el 2026-12-23.** Quedó para después: cambiar coeficientes por CSV y filtrar unidades (ver Transversal), y las mejoras de Reglas (Fase 3 de `docs/design/HOJA_DE_RUTA_DISENO.md`).

## Etapa 2. Mi unidad (residente)

**Qué se valida:** que un propietario o arrendatario entiende su unidad de un vistazo y puede autorizar a un visitante.

**Guion de demostración:** activar la invitación de un residente, entrar, ver el estado de cuenta de su unidad, generar un QR para un visitante y un pase temporal, y ver sus paquetes y movimientos.

| Orden | Pantalla                                                                    | Endpoints                                                                                                                         | Dependencia del backend                                                                                       |
| ----- | --------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------- |
| 1     | **Mi unidad**: quiénes viven, estado de cuenta                              | `GET /me`, `GET /account-status/units/{id}/standing` e `items`                                                                    | Ninguna                                                                                                       |
| 2     | **Visitantes**: QR de visitante y pases, crear y anular                     | `/units/{id}/visitor-qrs`, `/units/{id}/passes` y sus `void`                                                                      | Ninguna                                                                                                       |
| 3     | **Paquetes y movimientos** de mi unidad                                     | `GET /units/{id}/packages`, `GET /units/{id}/movements`                                                                           | Ninguna                                                                                                       |
| 4     | **Bandeja** de notificaciones                                               | Ninguno                                                                                                                           | **No existe**: el módulo de notificaciones solo envía correos. Queda como vista previa hasta que haya un hito |
| 5     | **Personas de la unidad**: hogar, arrendatario y contrato, según quién eres | `GET /units/{id}/relations`; `POST` en `tenants`, `household`, `relations/{id}/close`, `lease-end`, `not-renewing`, `lease-dates` | Ninguna. Retirar a un propietario o a un arrendatario, o cancelar un arriendo, es de la administración        |

**Diseño:** aprobado por el autor el 2026-12-14 (MC · 7 Mockup · Etapa 2 · Mi unidad, indexado en `docs/design/README.md`). Decisiones del 2026-12-14: (1) el QR se dibuja en el navegador con una librería pequeña sin dependencias propias, en ESM y con salida SVG, siempre oscuro sobre blanco con margen, también en modo noche; el código escrito queda visible como respaldo; la librería entra con `pnpm` en versión exacta, que pase `minimumReleaseAge` y la auditoría, y se verifica el largo real del `token` para que se lea bien en un celular (aprobado por el autor). (2) Barra inferior en el celular, decidida por el agente (decisión técnica de interfaz, a revisión del autor): solo en pantallas de celular y solo para residentes, con Mi unidad, Visitantes, Paquetes y "Más" (la hoja del mockup con el resto del menú); en escritorio y en el panel de administración sigue el menú aprobado. Razón: el uso típico es con una mano y el mockup aprobado ya la dibuja; no hay dos menús a la vez en la misma pantalla.

**Estado (2026-12-23):**

- [x] Mi unidad, Personas de la unidad, Visitantes, y Paquetes y movimientos (PR #63)
- [x] Recorrido del guion de demostración (PR #63), en Chromium (escritorio y celular) contra el backend real; el QR dibujado se decodifica al código exacto

**Etapa cerrada el 2026-12-23 por decisión del autor.** Quedó para después: el inicio del residente («Para ti hoy»), como tarea aparte en Transversal, y la Bandeja, que sigue como vista previa porque no tiene backend.

## Etapa 3. Portería

**Qué se valida:** que el portero opera con una sola mano desde el celular, rápido y sin errores.

**Guion de demostración:** como portero, registrar la entrada del visitante con el QR que generó el residente en la etapa 2, registrar una entrada por documento, recibir un paquete, entregarlo y consultar los movimientos de la portería.

| Orden | Pantalla                                        | Endpoints                                                                                       | Dependencia del backend                                               |
| ----- | ----------------------------------------------- | ----------------------------------------------------------------------------------------------- | --------------------------------------------------------------------- |
| 1     | **Porterías** del conjunto (crear y listar)     | `GET`, `POST /gates`                                                                            | Ninguna                                                               |
| 2     | **Entradas y salidas**: QR, pase o documento    | `POST /gate/entries`, `/gate/exits`, `/gate/movements/by-document`; `GET /units/{id}/residents` | La lectura del QR con la cámara es del navegador; no necesita backend |
| 3     | **Paquetes**: recibir y entregar                | `GET`, `POST /gate/packages`; `POST /gate/packages/{id}/deliver`                                | Ninguna                                                               |
| 4     | **Minuta**: movimientos de una portería por día | `GET /gates/{id}/movements`                                                                     | Ninguna                                                               |
| 5     | **Borrado de datos de un visitante** a petición | `POST /visitors/{id}/erase`                                                                     | Ninguna                                                               |

**Diseño:** MC · 11 Mockup · Etapa 3 · Portería, aprobado por el autor el 2026-12-23, con dos decisiones: la lista de residentes le dice al portero quién puede autorizar por citófono (sí o no, sin decir si es propietario o arrendatario), y el documento al escanear es un paso opcional.

**Hueco del backend, cerrado (PR #65, 2026-12-23):** el portero no podía listar unidades (`GET /units` exige `units.manage`), y los paquetes y movimientos solo traen `unit_id`. Ahora `GET /gate/units`, para `gatehouse.operate`, da el id, la torre y el número de cada unidad, y `GET /units/{id}/residents` dice quién puede autorizar (`can_authorise`). Las pantallas 2 a 4 ya no esperan nada del backend.

**Código corto para escribir a mano, aprobado por el autor (2026-12-23; detalles el 2026-12-24):** si la cámara no sirve, el portero elige la unidad y escribe los 6 números que el residente ve bajo el QR y que también lleva la imagen que comparte. Va en un cambio aparte, con el backend. Las reglas están en `src/mi_conjunto/gatehouse/CLAUDE.md`.

**Estado (2026-12-27):**

- [x] Porterías: lista para quien opera la portería y creación solo para la administración (PR #66, 2026-12-23)
- [x] Entradas y salidas: QR, pase, citófono, residente y búsqueda por documento (PR #68, 2026-12-24)
- [x] Código corto del visitante, para cuando la cámara no sirve (PR #69, 2026-12-25)
- [x] Paquetes: recibir y entregar (PR #71, 2026-12-27)
- [x] Minuta: por día y por documento (PR #71, 2026-12-27)
- [x] Borrado de datos de un visitante, en la pantalla Porterías (PR #71, 2026-12-27)
- [x] Cierre de la etapa (PR #71, 2026-12-27). El guion de demostración se recorrió en Chromium contra el backend real, con el código corto en lugar de la cámara

**Etapa cerrada el 2026-12-27.**

**Límites conocidos del backend:** los paquetes sin entregar, la minuta de un día y la búsqueda por documento devuelven como máximo 100 resultados, sin paginación. Las pantallas lo avisan. En el borrado de datos importa más: si una persona tiene más de 100 movimientos en el año, los datos de sus visitas más antiguas no se alcanzan desde la app.

## Etapa 4. Asambleas

**Qué se valida:** que una asamblea completa se puede llevar desde la app: convocatoria, asistencia, quórum, votación y acta.

**Guion de demostración:** convocar una asamblea, otorgar un poder, abrirla, registrar asistencia con el código y de forma manual, abrir una pregunta, votar desde dos unidades, cerrarla, ver el resultado y descargar el acta.

| Orden | Pantalla                                                      | Endpoints                                                            | Dependencia del backend                                                                       |
| ----- | ------------------------------------------------------------- | -------------------------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| 1     | **Asambleas**: listado, convocar y cancelar                   | `GET`, `POST /assemblies`; `GET /assemblies/{id}`; `POST .../cancel` | B6 y B8                                                                                       |
| 2     | **Poderes**: otorgar y revocar                                | `/assemblies/{id}/proxies` y `revoke`                                | B2, B3 y B6                                                                                   |
| 3     | **Asistencia**: código, registro y registro manual            | `/attendance/code`, `/attendance`, `/attendance/manual`              | B1, B4 y B6                                                                                   |
| 4     | **Conducción**: abrir y cerrar la asamblea, quórum, preguntas | `open`, `close`, `/questions` y sus `open`, `close`                  | B1, B5, B6 y B7. No hay tiempo real: la pantalla se actualiza consultando cada pocos segundos |
| 5     | **Votación** del residente y **resultados**                   | `/questions/{id}/vote`, `/result`, `/votes`                          | B5 y B9. Sin tiempo real, igual que la anterior                                               |
| 6     | **Acta** en PDF                                               | `GET`, `POST /assemblies/{id}/minutes`                               | Ninguna                                                                                       |

**Diseño:** MC · 12 Mockup · Etapa 4 · Asambleas, en revisión desde el 2026-12-27. No se construye hasta que el autor lo apruebe. La tabla que une cada acción con su endpoint está en el propio mockup.

**Huecos del backend que encontró el mockup (2026-12-27).** En el mockup llevan la marca «Falta B…». Ninguno está aprobado ni construido:

| Hueco | Qué falta                                                                                                                                                                      |
| ----- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| B1    | Leer el quórum en vivo antes de abrir una pregunta: hoy solo llega con `quorum_coefficient`, al abrirla                                                                        |
| B2    | Elegir como apoderado a una persona de otra unidad; depende de la decisión sobre privacidad                                                                                    |
| B3    | El nombre y la unidad en cada poder: `GET /proxies` solo trae ids                                                                                                              |
| B4    | Que el residente lea la asistencia ya registrada de sus unidades y de las que representa                                                                                       |
| B5    | Qué unidades presentes no pueden votar: `may_vote` se guarda, pero ninguna ruta lo devuelve                                                                                    |
| B6    | El plazo para estar al día y el tope de poderes para el residente (`GET /rules` responde 403), y las unidades, las reglas y los nombres para quien solo tiene `events.convene` |
| B7    | Corregir o descartar una pregunta que no se ha abierto                                                                                                                         |
| B8    | Avisar a los propietarios cuando se cancela una asamblea                                                                                                                       |
| B9    | Un código de causa en los 403 y 409: hoy solo traen un texto en inglés                                                                                                         |

**Decisiones pendientes del autor (presentadas el 2026-12-27):** cómo se elige al apoderado de otra unidad, quién ve Asambleas y recibe la convocatoria, quién descarga el acta, si el voto secreto oculta los totales mientras la pregunta está abierta, quién ve el quórum en vivo, si se avisa la cancelación, si los residentes ven las preguntas antes de la asamblea y cómo vota quien no tiene celular o cuenta.

**Pendiente del abogado:** la segunda convocatoria, el quórum con morosos y la sentencia C-522. El mockup no los da por resueltos.

## Etapas 5 a 7. Módulos que esperan al backend

| Etapa                     | Pantallas                                                                                        | Dependencia del backend |
| ------------------------- | ------------------------------------------------------------------------------------------------ | ----------------------- |
| 5. Sorteo de parqueaderos | Inscripción y filtros, lista congelada al corte, sorteo verificable, resultado y lista de espera | Hito M12 sin construir  |
| 6. Reservas               | Zonas comunes y sus reglas, solicitud del residente, aprobación o rechazo con motivo             | Hito M13 sin construir  |
| 7. Solicitudes            | Crear una solicitud, estados, asignación e historial                                             | Hito M14 sin construir  |

Mientras tanto, cada una sigue como vista previa en el menú. Su mockup puede adelantarse cuando el diseño del hito del backend esté aprobado.

## Transversal

Se intercalan entre etapas cuando hagan falta para una demostración. Ninguno bloquea a las etapas anteriores.

| Tema                           | Qué falta                                                                                                              | Dependencia del backend                                                                           |
| ------------------------------ | ---------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------- |
| Plataforma: lista de conjuntos | Filtro y enlace para entrar a un conjunto                                                                              | Ninguna: el backend deja entrar al administrador de plataforma con todos los permisos de personal |
| Plataforma: inicio             | Cifras reales (conjuntos, administradores, invitaciones)                                                               | No hay endpoint de cifras                                                                         |
| Unidades                       | Filtro por torre y número; cambiar coeficientes por CSV                                                                | Ninguna (`PATCH /units`). Crear una unidad suelta no tiene endpoint                               |
| Inicio del residente           | «Para ti hoy» en lugar de la tarjeta de ejemplo (sale de la etapa 2, 2026-12-23). Mockup MC · 10 en revisión del autor | Ninguna                                                                                           |
| Cuenta                         | Recuperar contraseña                                                                                                   | No hay endpoint                                                                                   |
| Correo                         | Que las invitaciones lleguen de verdad                                                                                 | El proveedor es simulado hasta M15                                                                |
| Avisos internos                | Pantalla "Avisos"                                                                                                      | Sin hito asignado                                                                                 |
| App instalable                 | Instalación en el celular y comportamiento sin conexión                                                                | Ninguna                                                                                           |
