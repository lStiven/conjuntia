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
| 4. Asambleas              | Convocar, asistencia, poderes, votación, resultados y acta                         | Aprobado (MC 12)         | Listo (M11), con huecos |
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

**Diseño:** MC · 12 Mockup · Etapa 4 · Asambleas, aprobado por el autor el 2026-12-28 con las decisiones de abajo ya aplicadas. La tabla que une cada acción con su endpoint está en el propio mockup.

**Decisiones del autor (2026-12-28):**

| Tema                           | Decisión                                                                                                                                             |
| ------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| Apoderado de otra unidad       | Con un código que esa persona le da al propietario. Nadie busca vecinos por nombre                                                                   |
| Dónde se ve ese código         | En el menú «Más», para todo residente con cuenta                                                                                                     |
| Quién ve Asambleas             | Propietarios, quien convoca y quien tenga un poder vigente (solo esa asamblea). Cambia la regla de M11, que dejaba leer a toda persona de una unidad |
| Convocatoria                   | Por correo, solo a los propietarios                                                                                                                  |
| Acta                           | La descarga solo la administración                                                                                                                   |
| Voto secreto                   | Oculta los totales mientras la pregunta está abierta                                                                                                 |
| Quórum en vivo                 | Lo ven la administración y la pantalla de la sala; los residentes, desde que se abre una pregunta                                                    |
| Cancelación                    | Se avisa por correo a los propietarios y a los apoderados vigentes                                                                                   |
| Preguntas antes de la asamblea | Los propietarios las ven como «Preguntas previstas»; se corrigen o descartan hasta que se abren                                                      |
| Registrado a mano              | Vota con su propia cuenta desde otro dispositivo. La administración no vota por nadie                                                                |

**Por confirmar por el autor:** quien solo tiene el permiso de convocar ve cuántas unidades presentes no votan, y ve cuáles solo si también gestiona unidades. Es la opción que respeta la regla de estado de cuenta, y el diseño la usa mientras tanto.

**Huecos del backend.** Los nueve tienen su diseño (ruta, permiso, respuesta, errores y pruebas) en `src/mi_conjunto/assemblies/CLAUDE.md`. Ninguno está construido.

**Orden propuesto de las PR.** Primero el backend:

| Orden | PR del backend                               | Huecos                   | Por qué en ese lugar                                                                    |
| ----- | -------------------------------------------- | ------------------------ | --------------------------------------------------------------------------------------- |
| 1     | Código de causa en 403 y 409                 | B9                       | Cambia la forma de los errores: conviene antes de agregar rutas y de que la web los lea |
| 2     | Quién lee, «mis unidades» y el plazo         | B4, B5 y B6 (residente)  | Aplica la nueva regla de lectura, de la que dependen las demás lecturas                 |
| 3     | Quórum en vivo y datos para quien convoca    | B1, B5 y B6 (convocante) | Solo lecturas; las usan las pantallas 7, 9 y 10                                         |
| 4     | Código de apoderado y nombres en los poderes | B2 y B3                  | Trae una tabla nueva y toca privacidad: revisión de seguridad propia                    |
| 5     | Corregir y descartar preguntas               | B7                       | Cambia los estados de una pregunta                                                      |
| 6     | Correo de cancelación                        | B8                       | Independiente; hace falta para la pantalla 7                                            |

Después, una pantalla por PR:

| Orden | Pantalla                                                                           | Endpoints                                                                                                                                 | Necesita                                                   |
| ----- | ---------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------- |
| 7     | **Asambleas**: listado, convocar y cancelar                                        | `GET`, `POST /assemblies`; `GET /assemblies/{id}`; `POST .../cancel`; `GET /assemblies/convening-rules`                                   | PR 1, 2, 3 y 6                                             |
| 8     | **Poderes** y **Mi código de apoderado**                                           | `/assemblies/{id}/proxies`, `holder` y `revoke`; `/proxy-code`; `my-units`                                                                | PR 1, 2 y 4                                                |
| 9     | **Abrir y asistencia**: comprobaciones, código, registro, registro a mano y quórum | `opening-check`, `open`, `units`, `/attendance`, `/attendance/code`, `/attendance/manual`, `/attendance/not-voting`, `quorum`, `my-units` | PR 1, 2 y 3                                                |
| 10    | **Preguntas**: crear, corregir, descartar, abrir y cerrar                          | `/questions` y sus `open`, `close` y `discard`; `/result`                                                                                 | PR 1, 3 y 5. Sin tiempo real: consulta cada pocos segundos |
| 11    | **Votación** del residente y **resultados**                                        | `/questions/{id}/vote`, `/result`, `/votes`; `my-units`                                                                                   | PR 1 y 2. Sin tiempo real, igual que la anterior           |
| 12    | **Cierre y acta** en PDF, y recorrido completo de la etapa                         | `close`; `GET`, `POST /assemblies/{id}/minutes`                                                                                           | Ninguna                                                    |

El menú muestra Asambleas a los propietarios y a quien convoca. A un residente que no es propietario se la muestra si `GET /assemblies` le devuelve alguna, porque `/me` no sabe de poderes.

**Pendiente del abogado, sin resolver:**

- La segunda convocatoria, el quórum con morosos y la sentencia C-522.
- Si la administración puede dar un poder en nombre de un propietario.
- Cómo vota quien no tiene cuenta.
- La base del 70 %: la app usa los coeficientes presentes; el art. 46 habla de los que integran el conjunto.
- La mayoría simple (encontrado el 2026-12-28): la app compara el Sí contra el No; el art. 45 pide la mitad más uno de los coeficientes representados en la sesión.

Las dos últimas pueden cambiar si una pregunta queda aprobada. Las pantallas se pueden construir, pero la app no debería usarse en una asamblea real hasta tener la respuesta.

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
