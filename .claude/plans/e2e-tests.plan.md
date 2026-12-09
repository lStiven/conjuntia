# Plan: pruebas e2e de Mi Conjunto

**Estado**: plan aprobado en lo general (2026-12-08); se ejecuta y se itera por fases.
**Complejidad**: Grande (7 fases, cada una se cierra con sus pruebas en verde antes de seguir).
**Origen**: `ROADMAP.md`, ítem «Full test round of the whole app at the close of M10» (autor,
2026-12-08): e2e de backend y web juntos, de M0 a M10, más la verificación de los tests `(C)`.

## Resumen

Una suite e2e que recorre el sistema por HTTP contra un `uvicorn` real y una base de datos propia
(`<POSTGRES_DB>_e2e`), y por navegador (Playwright) contra la web. Cubre los recorridos críticos,
verifica los datos que quedan en PostgreSQL, mide la velocidad y ataca la seguridad. No sustituye
las pruebas de integración (`TestClient`, en proceso): prueba lo que ellas no pueden, que es la red,
las cabeceras, las cookies, el proceso real, los permisos de la base y el navegador.

**Alcance hoy**: M0–M10 (identity, communities, residents, account_status, shared, notifications,
gatehouse). Gatehouse se fusionó en master (PR #28); su fase G ya está en marcha.
**Web**: solo landing, login e `/inicio` provisional; no existen más pantallas.

## Validación del plan (2026-12-09)

Contrastado con el código en la rama `e2e-suite` (igual a master `bb2f303`):

- **Cambia el alcance:** gatehouse (M10) ya está en master (PR #28). La fase G deja de esperar y
  el alcance pasa a M0–M10. El servidor e2e necesita DynamoDB Local: la corrida crea sus propias
  tablas (`e2e_gate_log_*`, `e2e_delivery_log_*`) y las borra al terminar.
- **Faltaba resiliencia** (pedida por el autor): nueva fase R (R1–R5, abajo).
- **Correcto:** límites 413/408/415, 429 de login con `Retry-After`, cookie `mc_refresh`, CSRF,
  token de invitación sin estado (la respuesta de `POST /identity/invitations` ya trae el `id`, no
  hace falta leerlo con el rol propietario), `pool_pre_ping`, presupuesto de entrada p95 < 300 ms
  (regla del módulo, no inventado).
- **Restricción de la suite:** todo sale de 127.0.0.1. Emitir está limitado a 60 QR y 60 pases
  por hora y dirección, y el login a 20 fallos por IP en 15 min: cada prueba emite pocos códigos y
  las de fuerza bruta usan pocos fallos.

### Hallazgos del producto

| ID | Hallazgo | Tipo | Estado |
| --- | --- | --- | --- |
| F1 | No hay ruta para registrar a personal sin unidad (un vigilante): `role-assignments` pide una persona, y una persona solo nace como propietario, inquilino, hogar o primer administrador | Decisión de negocio | Resuelto 2026-12-09: opción A del autor, `POST /communities/{id}/staff` (`units.manage`) |
| F2 | `POST /visitors/{visitor_id}/erase` pide un id que ninguna respuesta de la API devuelve; la administración no puede borrar desde la app (las pruebas de integración lo leen con SQL) | Bug del producto (técnico) | Resuelto 2026-12-09: `visitor_id` en las respuestas de QR y pase |

| F3 | Un byte NUL (`\x00`) en un campo de texto JSON llegaba a PostgreSQL y respondía 500 con la traza en el log (fase 3, S11) | Bug del producto (técnico) | Resuelto 2026-12-09: manejador en `shared` que responde 422 (`nul_character`) cuando psycopg rechaza el NUL; prueba unitaria y e2e |
| F4 | `GET /units/{id}/movements` y `/residents` (gatehouse) respondían `200 []` a una unidad de otro conjunto o inexistente, en vez del 404 de las demás rutas (fase 3, S2). No revelaba nada, porque ambas respuestas eran iguales | Bug del producto (técnico) | Resuelto 2026-12-09: 404 `Unit not found` antes del 403; pruebas de integración actualizadas |

**Revisión de F1 y F2 (2026-12-09):** `code-reviewer` y `security-reviewer` no hallaron fugas ni
problemas de aislamiento. Lo bloqueante: el tope de 20 registros de personal por hora estaba
aplicado pero sin declarar el 429, sin pruebas y con el `CLAUDE.md` diciendo «sin tope». Quedó
completado: 429 y 409 declarados, `openapi.json` regenerado, pruebas unitarias de `staff_wait`,
de integración (429, `Retry-After`, fila `staff_registered`) y `(C)` (comprobado que falla sin el
candado), espera acotada del candado (5 s, `StaffBusy` 409) y `residents/CLAUDE.md` al día.

**Segunda revisión (F3, F4 y el candado, 2026-12-09):** sin bloqueantes. Corregido:
- F4 se extendió a las cinco lecturas por unidad (también `visitor-qrs`, `passes` y `packages`),
  con el 403 primero como en las demás rutas, y una prueba de integración que recorre las cinco.
- Pruebas de `StaffBusy` (409 sin escribir nada) y de la restauración de `lock_timeout`.
- Prueba de integración del NUL contra el driver real, en la suite normal y no solo en la e2e.
- Las e2e de seguridad ya no imprimen secretos al fallar: informan por etiqueta.
- Queda como nota: la descripción del 404 en el contrato («Community not found…») no menciona
  «Unit not found». El modelo de error es el mismo, así que el cliente generado no cambia.

**Pendiente de F1 y F2 (2026-12-09), texto anterior:** el código está en la rama sin commit (ruta de personal,
migración `c4e7a9d1f2b3`, `visitor_id`). Falta pasarlo por `code-reviewer` y `security-reviewer`
(toca migración y permisos) y `just check-changed`. Pregunta abierta al autor: registrar personal
no tiene tope (cada registro envía una invitación); se propuso un tope por hora por conjunto.

## Fase R: resiliencia (añadida 2026-12-09)

| ID | Falla inyectada | Esperado | Estado |
| --- | --- | --- | --- |
| R1 | Servidor con tabla del registro de portería inexistente | La entrada responde 200; el trabajo queda `pending` con 1 intento y reintento futuro; el evento sigue pendiente | Pasa |
| R2 | `pg_terminate_backend` a todas las conexiones del pool | Las 10 peticiones siguientes, 200 | Pasa |
| R3 | Reinicio del proceso | El access token y la cookie de refresh siguen valiendo | Pasa |
| R4 | 4 `POST /internal/jobs/run` a la vez | Cada evento, un trabajo `done` con 1 intento y un ítem en DynamoDB | Pasa |
| R5 | DynamoDB vuelve: el reencolado entrega lo pendiente | Lo pendiente llega una vez | Pendiente: necesita esperar el backoff real (≥ 1 min) o un reloj controlable en el servidor e2e |

## Ya hecho

| Pieza | Archivo | Estado |
| --- | --- | --- |
| Servidor real + base `_e2e` + tablas DynamoDB propias + log a archivo + `start_server` | `tests/e2e/conftest.py` | Hecho, probado |
| Semilla: administrador de conjunto (no de plataforma), propietarios con cuenta, vigilante registrado como personal (`register_guard`), `fire_together`, `run_jobs` | `tests/e2e/helpers.py` | Hecho |
| Prueba de humo (2 tests) | `tests/e2e/api/test_smoke.py` | Pasa |
| Fase G: QR, doble escaneo (C), tope (C), pase, paquete y entrega (C), aislamiento, borrado | `tests/e2e/api/test_gatehouse_journey.py` | 8 pasan (incluye el vigilante registrado como personal) |
| Fase R: R1–R4 | `tests/e2e/api/test_resilience.py` | Pasan |
| Fase 3: S1–S16 | `test_security_*.py` (5 archivos) y la fixture `captured_logs` | 17 pasan (2026-12-09) |
| Fase 2: J1–J12 | `test_units_journey.py`, `test_identity_journey.py`, `test_residents_journey.py`, `test_account_status_journey.py`, `test_rules_and_jobs_journey.py` | 13 pasan (2026-12-09), estables en dos corridas |
| Receta `just e2e [ruta o -k]` | `justfile` | Hecha |
| Opt-in: sin `E2E=1` no se recoge nada | `collect_ignore_glob` | Verificado |

## Decisiones técnicas (a registrar si se aprueban)

| Decisión | Elección | Motivo |
| --- | --- | --- |
| Base de datos | `<POSTGRES_DB>_e2e`, recreada en cada corrida | No pisa `_test` ni la de desarrollo |
| Semilla | Todo por API, salvo la primera cuenta de plataforma (mismos casos de uso que `create_platform_admin.py`) | Es la única excepción que ya existe en el proyecto |
| Cuenta de administrador de conjunto | Invitar como plataforma, calcular el token con `INVITATION_SECRET` sobre el `id` que devuelve la propia respuesta de la invitación, activar | El correo simulado vive en la memoria del servidor y no se puede leer desde fuera |
| Cookie `Secure` | Se envía a mano en las pruebas (httpx no la manda por `http://`); `REFRESH_COOKIE_PATH=/identity` en el servidor de prueba | El servidor de prueba no tiene proxy |
| Velocidad | `pytest` + hilos + `httpx2`, sin dependencia nueva | k6 y locust descartados: binario externo o dependencia pesada |
| Navegador | Playwright, dependencia de desarrollo en `web/` | Aprobado por el autor |
| Presupuestos de latencia | Se fijan **tras** medir la línea base; cifras de partida: p95 < 300 ms lecturas, < 800 ms escrituras | No inventar números |
| Velocidad en CI | Solo humo con presupuestos holgados (2×) y cifras en el resumen del job; los umbrales estrictos se miden en local | Los runners compartidos son ruidosos: un umbral estricto daría falsos rojos |

## Estructura de archivos

```
tests/e2e/
  conftest.py                  # servidor, base, semilla (hecho)
  helpers.py                   # semilla por API (hecho)
  api/
    test_smoke.py              # hecho
    test_gatehouse_journey.py  # fase G (hecho)
    test_resilience.py         # fase R (hecho)
    test_units_journey.py      # fase 2: J1–J4
    test_identity_journey.py   # fase 2: J5–J7
    test_residents_journey.py  # fase 2: J8–J9
    test_account_status_journey.py  # fase 2: J10
    test_rules_and_jobs_journey.py  # fase 2: J11–J12
    test_security_auth.py      # fase 3
    test_security_isolation.py # fase 3
    test_security_permissions.py  # fase 3
    test_security_input.py     # fase 3
    test_security_leaks.py     # fase 3
    test_data_integrity.py     # fase 4
    test_concurrency_live.py   # fase 4
  perf/
    test_latency.py            # fase 4
    test_query_count.py        # fase 4
web/
  playwright.config.ts         # fase 5
  e2e/                         # fase 5
scripts/changed-areas.sh       # fase 6: gate `e2e`
tests/test_changed_areas.py    # fase 6: prueba del clasificador
.github/workflows/ci.yml       # fase 6: job `e2e`
```

## Fase 1: infraestructura (resto)

1. Hecho: `build_community` nombra un administrador de conjunto **que no es de plataforma**
   (invita, calcula el token, activa, `POST /communities/{id}/administrators`).
2. Sin fixture propia: la fixture `community` ya se llama dos veces para A y B (así lo hace la
   prueba de aislamiento de gatehouse). Se crea `two_communities` solo si la fase 3 la repite mucho.
3. A medias: cada servidor escribe su salida en `Server.log_path`. Falta la fixture
   `captured_logs` (la parte del log que escribió una prueba) para la fase 3 (fugas).

**Valida**: `just e2e tests/e2e/api/test_smoke.py`.

## Fase 2: recorridos críticos (API)

| ID | Recorrido | Se verifica |
| --- | --- | --- |
| J1 | Conjunto → unidades por CSV | 201; total ≤ 100 % + tolerancia; coeficientes como cadena con seis decimales |
| J2 | CSV rechazado | Fila mala, tower+number repetidos, total excedido → 422/409 y **ninguna unidad creada** |
| J3 | Carga repetida | El mismo CSV dos veces → 200 con todas omitidas, sin duplicados |
| J4 | Actualización de coeficiente (CSV y una unidad) | Cambia solo el coeficiente; fila de auditoría con quién y cuándo |
| J5 | Invitación → activar → login → `/me` | Token de un solo uso; segunda activación 404; `/me` con los datos correctos |
| J6 | Refresh y logout | Rotación; el token rotado vale 30 s; reutilizado después, la familia se revoca; logout 204 |
| J7 | Administrador de conjunto | Queda con sus permisos; `/me/communities` lista solo su conjunto |
| J8 | Residentes | Propietario, inquilino, hogar; límites por unidad; cerrar relación; arriendo (`lease-end`, `not-renewing`, `lease-dates`) |
| J9 | Roles | Crear rol, asignar, terminar; el permiso cambia al instante en la siguiente petición |
| J10 | Cartera | Crear partida, cerrar, `standing` por unidad; carga y cierre por CSV; cierre idempotente |
| J11 | Reglas | `PATCH /rules` cambia solo lo enviado; `/rules/changes` lista cada cambio; sin cambios no escribe |
| J12 | Cola de trabajos | `POST /internal/jobs/run` con el secreto procesa; sin secreto o con otro, 401 |

**Resultado (2026-12-09):** las 13 pasan. Ajustes respecto a la tabla, todos de la prueba y
ninguno del producto:
- J6: el token rotado y reutilizado **después** de los 30 s de gracia (revoca la familia) no se
  prueba aquí, porque exigiría una espera fija de 31 s. Lo cubre
  `tests/identity/integration/test_sessions.py` con reloj manual. En e2e se prueba la rotación,
  el uso dentro de la gracia (segunda pestaña) y que logout revoca toda la familia en la base.
  `expires_in` llega como los segundos que quedan con el reloj real (899–900), no 900 exactos.
- J8: un inquilino lo registra la propietaria (la administración recibe 403). Cancelar una
  tenencia futura lo hace `units.manage`: la propietaria no puede. Ese límite ya está anotado en
  `residents/CLAUDE.md` como pendiente con el autor.
- J10: «cierre idempotente» se lee como la clave `Idempotency-Key` de los archivos CSV
  (reenvío con la misma respuesta y `Idempotent-Replayed: true`); cerrar dos veces una partida
  responde 409.

## Fase 3: seguridad

| ID | Prueba | Esperado |
| --- | --- | --- |
| S1 | Administrador de A llama a cada ruta `/communities/{B}/...` | 404 con cuerpo y cabeceras **idénticos** a los de un id inexistente |
| S2 | Unidad de B pedida desde A (`/communities/{A}/units/{unitB}`) | 404 igual que una unidad inexistente |
| S3 | Sin token / token manipulado / token expirado | 401 con `WWW-Authenticate` |
| S4 | Cuenta deshabilitada con token vigente | Deja de servir en la siguiente petición |
| S5 | 6 contraseñas malas al mismo correo | A la 6.ª, 429 con `Retry-After`; 401 idéntico para correo desconocido y contraseña errónea |
| S6 | Cookie `mc_refresh` | `HttpOnly`, `Secure`, `SameSite=Strict`, ruta configurada; nunca en el cuerpo |
| S7 | Refresh y logout sin `X-Requested-With` o con otro `Origin` | 403 y nada cambia |
| S8 | Matriz rol × endpoint (sin sesión, miembro sin permiso, con permiso, plataforma) | 401 / 403 / 2xx / 2xx; no miembro de la comunidad → 404 |
| S9 | Límites de entrada | JSON > 1 MiB → 413; CSV > 2 MiB o > 5.000 filas → 413 sin crear nada; charset ≠ utf-8 → 415; cuerpo lento → 408 |
| S10 | Entradas malformadas | UUID inválido → 422; coeficiente como número JSON → 422; coma decimal → 422; fórmulas o comillas en celdas CSV no se interpretan |
| S11 | Inyección | `'`, `;`, `%00` y unicode en nombres y parámetros: se guardan literales o se rechazan, nunca 500 |
| S12 | Roles de base de datos | El rol de aplicación no es superusuario ni `BYPASSRLS`; sin contexto de conjunto no ve filas |
| S13 | Reutilización del pool | Peticiones alternadas de A y B nunca ven datos cruzados (ráfaga de 200) |
| S14 | Fugas en logs | Tras forzar errores, la salida del servidor no contiene contraseña, token, hash ni documento |
| S15 | Respuestas de error | 5xx sin traza ni valores enlazados |
| S16 | Identificadores | Ningún `id` se acepta del cliente en creaciones (se ignora o 422) |

**Resultado (2026-12-09):** las 17 pasan, en `test_security_isolation.py` (S1, S2, S13),
`test_security_auth.py` (S3–S7), `test_security_permissions.py` (S8, 66 casos),
`test_security_input.py` (S9–S11, S16) y `test_security_leaks.py` (S12, S14, S15).
- Encontró dos bugs del producto, ya corregidos: F3 (NUL → 500) y F4 (200 `[]` para una unidad
  ajena en dos lecturas de gatehouse).
- S4: no hay ruta para deshabilitar una cuenta; la prueba lo hace como un operador, con el rol
  propietario. Es la única escritura por SQL de la suite.
- S9: el cuerpo lento se prueba con un servidor propio con `BODY_READ_TIMEOUT_SECONDS=1`, para no
  esperar 30 s.
- S15: ninguna prueba logra hoy un 500 real a propósito. Se comprueba que ningún error de la prueba
  muestre trazas ni nombres internos, y que el log no tenga `Traceback`.
- Presupuesto de login por IP: S5 gasta 7 de los 20 fallos permitidos en 15 min; J5, 1.

## Fase 4: datos y velocidad

**Datos** (rol propietario, solo lectura, después de cada recorrido):
- D1 Sin filas huérfanas: cada FK compuesta `(community_id, id)` resuelve.
- D2 Unicidad: `(community_id, tower, number)`, NIT, correo en minúsculas.
- D3 Historia no borrada: relaciones y asignaciones cerradas con `valid_until`; auditorías con el
  recuento esperado y solo inserciones.
- D4 Coeficientes: suma exacta en `Decimal`, sin redondeo.
- D5 Toda tabla con `community_id` tiene RLS activa y forzada (sobre la base e2e real).
- C1 Dos cargas CSV simultáneas que juntas exceden el 100 %: una gana, la otra 409.
- C2 Doce intentos simultáneos de login al mismo correo: como máximo 5 evaluados.
- C3 Dos activaciones simultáneas de una invitación: un solo ganador.
- C4 Refresh simultáneo de un token robado y el del dueño: la familia queda revocada.

**Velocidad** (con Postgres sin otra carga; cualquier otro agente de pruebas debe estar parado):
- P0 Línea base: p50/p95/p99 de login, `/me`, listado de unidades, carga CSV, cartera, `standing`,
  con 1, 10 y 50 clientes concurrentes y un conjunto de 500 unidades. Se registra en
  `tests/e2e/perf/BASELINE.md` con la fecha, y **entonces** se fijan los presupuestos.
- P1 Presupuestos por endpoint, con margen sobre la línea base.
- P2 N+1: número de consultas por petición (evento de SQLAlchemy en el servidor de prueba, activado
  por variable de entorno) con tope por endpoint.
- P3 Carga de 5.000 filas CSV dentro del tiempo y sin crecer la memoria sin límite.
- P4 Login con coste argon2 real: tiempo por intento y efecto de la serialización por correo.
- P5 Cola: varios workers reclaman sin procesar dos veces el mismo trabajo.

## Fase 5: web con Playwright

Solo lo construido: landing, `/ingresar`, `/inicio`.
- W1 Landing carga y muestra «Lo que ya funciona» con la fecha y sin describir lo planeado como hecho.
- W2 Login con error: mensaje, foco y sin pistas sobre si el correo existe.
- W3 Login correcto → `/inicio` muestra la cuenta → cerrar sesión → vuelve a `/ingresar`.
- W4 `/inicio` sin sesión redirige a `/ingresar`.
- W5 Renovación: con el access token expirado, `/inicio` se renueva con la cookie sin pedir login.
- W6 Ningún token en `localStorage`, `sessionStorage` ni en la URL.
- W7 Móvil y escritorio; accesibilidad con axe; rendimiento con Lighthouse (solo informe).
- Se instala con `pnpm add -D @playwright/test`; navegadores en caché en CI; receta `just e2e-web`.
- Se amplía cuando existan más pantallas.

## Fase 6: CI por PR, solo si el cambio afecta a las e2e

**Criterio** (decisión del autor): corren por PR, pero solo cuando el cambio puede alterar su
resultado. No corren en el pre-push (son lentas); `just check-changed` no cambia.

1. `scripts/changed-areas.sh` añade dos salidas:
   - `e2e_api=true` si cambia `src/`, `migrations/`, `alembic.ini`, `scripts/app-role-grants.sql`,
     `scripts/create-app-role.sh`, `pyproject.toml`, `uv.lock`, `openapi.json`, `tests/e2e/`,
     `justfile` o `.github/workflows/ci.yml`.
   - `e2e_web=true` si cambia `web/` (salvo solo pruebas Vitest y documentación), `openapi.json`,
     `tests/e2e/` o `web/e2e/`.
   - No las activan: `*.md`, `.claude/`, `.githooks/`, `.devcontainer/`, `tests/` fuera de `e2e`,
     ni `scripts/` que no sean los de arriba.
   - Archivo desconocido: activa (falla seguro), como hoy.
   - El `eval` de `just check-changed` ignora las salidas nuevas: el pre-push no cambia.
2. `tests/test_changed_areas.py` prueba el clasificador sobre un repositorio git temporal, un caso
   por regla (documentación, solo web, backend, migración, `openapi.json`, `tests/e2e`, desconocido).
3. `ci.yml`: el job `changes` expone `e2e_api` y `e2e_web`; nuevo job `e2e` con
   `if: needs.changes.outputs.e2e_api == 'true' || needs.changes.outputs.e2e_web == 'true'` (un job
   omitido cuenta como pasado, así los checks requeridos siempre reportan). Servicios Postgres 17 y
   DynamoDB Local como en `check`; `scripts/create-app-role.sh`; secretos **desechables** generados
   en el job (`JWT_SECRET`, `JOB_RUNNER_SECRET`, `INVITATION_SECRET`, `GATEHOUSE_SECRET` distintos
   entre sí y de 32+ caracteres, más `WEB_BASE_URL`), nunca los reales.
   - Paso API: `just e2e tests/e2e/api` (si `e2e_api`).
   - Paso web: `playwright install --with-deps chromium` y `just e2e-web` (si `e2e_web`).
   - Paso velocidad: humo con presupuestos holgados; las cifras, al resumen del job.
   - Sube como artefactos los informes de Playwright (traza y capturas) solo si falla.
4. Sin `pull_request_target`; permisos `contents: read` como hoy.

## Fase 7: verificación de los tests `(C)` (pendiente del ROADMAP)

Para cada test de la lista del ROADMAP, quitar el candado o la restricción que protege la regla y
confirmar que el test **falla**; después restaurar. Es una comprobación manual y reversible sobre una
copia de trabajo, nunca se confirma el código roto. Lista: `test_invitation_concurrency`,
`test_sessions_concurrency`, `test_units_load_concurrency`, `test_coefficient_update_concurrency`,
`test_tolerance_concurrency`, `test_rules_change_concurrency`, `test_items_isolation_and_concurrency`,
`test_notice_concurrency`, `test_send_slots_concurrency`, `test_job_queue_concurrency`. Un test que
sigue en verde sin su candado no prueba nada: se reescribe (skill `concurrency-test`). Los cuatro ya
verificados el 2026-12-08 (login, último administrador, candado de unidad, candado de dirección) no se
repiten.

## Fase G: gatehouse (M10, en master desde el PR #28)

En `tests/e2e/api/test_gatehouse_journey.py`, 8 pasan: QR con su registro en DynamoDB por la cola,
doble escaneo simultáneo `(C)`, tope de QR por unidad bajo emisión simultánea `(C)`, pase temporal
(varias entradas hasta anularlo, la salida siempre), paquete con aviso y dos entregas simultáneas
`(C)`, código o unidad de otro conjunto igual a uno inexistente (404), borrado de un visitante
encontrado por la API, y vigilante registrado como personal que pierde la portería al terminar
su rol.

## Cómo iteramos

1. Se ejecuta la fase y se lista lo que falla.
2. Cada fallo se clasifica: **bug del producto** (se corrige el código y se añade la prueba de
   integración que faltaba), **prueba mal escrita** (se corrige la prueba) o **decisión de negocio
   ausente** (se pregunta al autor, en español, con valores por defecto).
3. No se baja un presupuesto ni se quita una prueba para ponerla en verde.
4. Cada fase termina con `just e2e <ruta>` verde y, si tocó `src/`, con `just check-changed`.
5. Los hallazgos que toquen RLS, auth o migraciones pasan por `security-reviewer`.

## Riesgos

| Riesgo | Probabilidad | Mitigación |
| --- | --- | --- |
| Otra sesión corre tests a la vez | Alta | Base `_e2e` propia; no correr dos e2e a la vez; las de velocidad con Postgres libre |
| Pruebas lentas | Media | Semilla por API una vez por módulo; esperas por condición, nunca `sleep` fijo |
| Falsos rojos de velocidad en CI | Alta | Humo holgado en CI; umbrales estrictos solo en local |
| Datos personales | Baja | Todo sintético; ningún log de fallo imprime credenciales |
| El clasificador omite un caso y una e2e no corre | Media | Archivo desconocido activa; prueba del clasificador; revisión al añadir carpetas |
| `Secure` impide enviar la cookie por `http://` | Cierta | Cabecera `Cookie` manual en las pruebas |
| Romper un candado para la fase 7 y dejarlo roto | Baja | Solo en copia de trabajo, `git diff` limpio al terminar |

## Aceptación

- [ ] Fases 1–5 con sus IDs en verde en local, con la salida real de `just e2e`.
- [ ] Línea base de velocidad registrada y presupuestos fijados con el autor.
- [ ] Gate `e2e` en el clasificador con su prueba, y job `e2e` en CI, comprobados con un PR de solo
      documentación (no corre) y uno de `src/` (corre).
- [ ] Fase 7: los 10 tests `(C)` fallan sin su candado.
- [ ] `just check-changed` en verde, sin gates omitidos.
- [ ] `ROADMAP.md` (ítem de la ronda completa), `CLAUDE.md` (comandos) y `README.md` actualizados
      **solo después** del merge con CI en verde.
