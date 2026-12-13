# Plan: pruebas e2e de Mi Conjunto

**Estado (2026-12-11):** las fases 1 a 3, G y R1–R4 están hechas y verificadas: `just e2e` da **44 pasan en unos 46 s** (2026-12-11). Quedan las fases 4 a 7 y R5, que esperan a que el backend avance.
**Dónde está lo hecho:** `tests/e2e/README.md` (qué cubre cada fase, cómo ejecutarlas, reglas para añadir pruebas) y los propios archivos de `tests/e2e/`. Este plan solo guarda lo que ese README no tiene: el diseño de lo pendiente, las decisiones, lo aprendido y los riesgos.
**Origen:** `ROADMAP.md`, ítem «Full test round of the whole app at the close of M10» (autor, 2026-12-08).

## Cuando el backend crezca (M11 en adelante)

Las e2e cubren M0–M10. Antes de cerrar un hito nuevo hay que añadir su recorrido (como `test_gatehouse_journey.py` para M10) y, si toca RLS, auth o migraciones, su caso de seguridad. Las asambleas (M11) y lo que siga no tienen e2e todavía. La web solo tiene landing, login e `/inicio`; la fase 5 se amplía cuando existan más pantallas.

## Decisiones técnicas

| Decisión | Elección | Motivo |
| --- | --- | --- |
| Base de datos | `<POSTGRES_DB>_e2e`, recreada en cada corrida | No pisa `_test` ni la de desarrollo |
| Semilla | Todo por API, salvo la primera cuenta de plataforma (mismos casos de uso que `create_platform_admin.py`) | Es la única excepción que ya existe en el proyecto |
| Cuenta de administrador de conjunto | Invitar como plataforma, calcular el token con `INVITATION_SECRET` sobre el `id` de la respuesta, activar | El correo simulado vive en la memoria del servidor y no se puede leer desde fuera |
| Cookie `Secure` | Se envía a mano en las pruebas (httpx no la manda por `http://`); `REFRESH_COOKIE_PATH=/identity` en el servidor de prueba | El servidor de prueba no tiene proxy |
| Velocidad | `pytest` + hilos + `httpx2`, sin dependencia nueva | k6 y locust descartados: binario externo o dependencia pesada |
| Navegador | Playwright, dependencia de desarrollo en `web/` | Aprobado por el autor |
| Presupuestos de latencia | Se fijan **tras** medir la línea base; cifras de partida: p95 < 300 ms lecturas, < 800 ms escrituras | No inventar números |
| Velocidad en CI | Solo humo con presupuestos holgados (2×) y cifras en el resumen del job; umbrales estrictos solo en local | Los runners compartidos son ruidosos: un umbral estricto daría falsos rojos |

## Lo aprendido (para no repetir errores)

- **Presupuestos por IP:** todo sale de 127.0.0.1. Emitir está limitado a 60 QR y 60 pases por hora y dirección, y el login a 20 fallos por IP en 15 min. La suite gasta 8 de esos 20: una prueba nueva de fuerza bruta debe ser pequeña.
- **J6 (sesiones):** el token rotado y reutilizado *después* de los 30 s de gracia no se prueba en e2e (exigiría esperar 31 s); lo cubre `tests/identity/integration/test_sessions.py` con reloj manual. `expires_in` llega como los segundos que quedan con el reloj real (899–900), no 900 exactos.
- **J8 (residentes):** un inquilino lo registra la propietaria (la administración recibe 403). Cancelar una tenencia futura lo hace `units.manage`; la propietaria no puede. Ese límite está anotado en `residents/CLAUDE.md` como pendiente con el autor.
- **J10 (cartera):** «cierre idempotente» es la clave `Idempotency-Key` de los CSV (reenvío con la misma respuesta y `Idempotent-Replayed: true`); cerrar dos veces una partida responde 409.
- **S4:** no hay ruta para deshabilitar una cuenta; la prueba lo hace como un operador, con el rol propietario. Es la única escritura por SQL de la suite.
- **S9:** el cuerpo lento se prueba con un servidor propio con `BODY_READ_TIMEOUT_SECONDS=1`, para no esperar 30 s.
- **S15:** ninguna prueba logra hoy un 500 real a propósito; se comprueba que ningún error muestre trazas ni nombres internos.
- **Hallazgos que encontró la suite en el producto (todos corregidos):** F1, no había ruta para registrar personal sin unidad (`POST /communities/{id}/staff`, tope de 20 por hora); F2, `visitor_id` no salía en las respuestas de QR y pase; F3, un byte NUL en un texto JSON daba 500 (ahora 422 `nul_character`); F4, las lecturas por unidad de gatehouse respondían `200 []` a una unidad ajena en vez de 404.
- **Nota abierta:** la descripción del 404 en el contrato («Community not found…») no menciona «Unit not found». El modelo de error es el mismo, así que el cliente generado no cambia.

## R5: reencolado cuando DynamoDB vuelve (pendiente)

DynamoDB vuelve y el reencolado entrega lo pendiente una sola vez. Necesita esperar el backoff real (≥ 1 min) o un reloj controlable en el servidor e2e.

## Fase 4: datos y velocidad (pendiente)

Archivos previstos: `tests/e2e/api/test_data_integrity.py`, `tests/e2e/api/test_concurrency_live.py`, `tests/e2e/perf/test_latency.py`, `tests/e2e/perf/test_query_count.py`.

**Datos** (rol propietario, solo lectura, después de cada recorrido):
- D1 Sin filas huérfanas: cada FK compuesta `(community_id, id)` resuelve.
- D2 Unicidad: `(community_id, tower, number)`, NIT, correo en minúsculas.
- D3 Historia no borrada: relaciones y asignaciones cerradas con `valid_until`; auditorías con el recuento esperado y solo inserciones.
- D4 Coeficientes: suma exacta en `Decimal`, sin redondeo.
- D5 Toda tabla con `community_id` tiene RLS activa y forzada (sobre la base e2e real).
- C1 Dos cargas CSV simultáneas que juntas exceden el 100 %: una gana, la otra 409.
- C2 Doce intentos simultáneos de login al mismo correo: como máximo 5 evaluados.
- C3 Dos activaciones simultáneas de una invitación: un solo ganador.
- C4 Refresh simultáneo de un token robado y el del dueño: la familia queda revocada.

**Velocidad** (Postgres sin otra carga; ningún otro agente de pruebas en marcha):
- P0 Línea base: p50/p95/p99 de login, `/me`, listado de unidades, carga CSV, cartera, `standing`, con 1, 10 y 50 clientes y un conjunto de 500 unidades. Se registra en `tests/e2e/perf/BASELINE.md` con la fecha, y **entonces** se fijan los presupuestos.
- P1 Presupuestos por endpoint, con margen sobre la línea base.
- P2 N+1: consultas por petición (evento de SQLAlchemy en el servidor de prueba, activado por variable de entorno) con tope por endpoint.
- P3 Carga de 5.000 filas CSV dentro del tiempo y sin crecer la memoria sin límite.
- P4 Login con coste argon2 real: tiempo por intento y efecto de la serialización por correo.
- P5 Cola: varios workers reclaman sin procesar dos veces el mismo trabajo.

## Fase 5: web con Playwright (pendiente)

Solo lo construido: landing, `/ingresar`, `/inicio`. Archivos previstos: `web/playwright.config.ts` y `web/e2e/`.
- W1 Landing carga y muestra «Lo que ya funciona» con la fecha y sin describir lo planeado como hecho.
- W2 Login con error: mensaje, foco y sin pistas sobre si el correo existe.
- W3 Login correcto → `/inicio` muestra la cuenta → cerrar sesión → vuelve a `/ingresar`.
- W4 `/inicio` sin sesión redirige a `/ingresar`.
- W5 Renovación: con el access token expirado, `/inicio` se renueva con la cookie sin pedir login.
- W6 Ningún token en `localStorage`, `sessionStorage` ni en la URL.
- W7 Móvil y escritorio; accesibilidad con axe; rendimiento con Lighthouse (solo informe).
- Se instala con `pnpm add -D @playwright/test`; navegadores en caché en CI; receta `just e2e-web`.

## Fase 6: CI por PR, solo si el cambio afecta a las e2e (pendiente)

**Criterio** (decisión del autor): corren por PR, pero solo cuando el cambio puede alterar su resultado. No corren en el pre-push (son lentas); `just check-changed` no cambia.

1. `scripts/select_tests.py` (que reemplazó a `scripts/changed-areas.sh` el 2026-12-13) añade dos salidas al plan:
   - `e2e_api=true` si cambia `src/`, `migrations/`, `alembic.ini`, `scripts/app-role-grants.sql`, `scripts/create-app-role.sh`, `pyproject.toml`, `uv.lock`, `openapi.json`, `tests/e2e/`, `justfile` o `.github/workflows/ci.yml`.
   - `e2e_web=true` si cambia `web/` (salvo solo pruebas Vitest y documentación), `openapi.json`, `tests/e2e/` o `web/e2e/`.
   - No las activan: `*.md`, `.claude/`, `.githooks/`, `.devcontainer/`, `tests/` fuera de `e2e`, ni `scripts/` que no sean los de arriba.
   - Archivo desconocido: activa (falla seguro), como hoy.
   - El `eval` de `just check-changed` ignora las salidas nuevas: el pre-push no cambia.
2. `tests/test_select_tests.py` prueba esas salidas sobre su repositorio git temporal, un caso por regla (documentación, solo web, backend, migración, `openapi.json`, `tests/e2e`, desconocido).
3. `ci.yml`: el job `plan` expone `e2e_api` y `e2e_web`; nuevo job `e2e` con `if: needs.plan.outputs.e2e_api == 'true' || needs.plan.outputs.e2e_web == 'true'` (un job omitido cuenta como pasado, así los checks requeridos siempre reportan). Servicios Postgres 17 y DynamoDB Local como en `check`; `scripts/create-app-role.sh`; secretos **desechables** generados en el job (`JWT_SECRET`, `JOB_RUNNER_SECRET`, `INVITATION_SECRET`, `GATEHOUSE_SECRET` distintos entre sí y de 32+ caracteres, más `WEB_BASE_URL`), nunca los reales.
   - Paso API: `just e2e tests/e2e/api` (si `e2e_api`).
   - Paso web: `playwright install --with-deps chromium` y `just e2e-web` (si `e2e_web`).
   - Paso velocidad: humo con presupuestos holgados; las cifras, al resumen del job.
   - Sube como artefactos los informes de Playwright (traza y capturas) solo si falla.
4. Sin `pull_request_target`; permisos `contents: read` como hoy.

## Fase 7: verificación de los tests `(C)` (pendiente del ROADMAP)

Para cada test de la lista del ROADMAP, quitar el candado o la restricción que protege la regla y confirmar que el test **falla**; después restaurar. Es una comprobación manual y reversible sobre una copia de trabajo, nunca se confirma el código roto. Lista: `test_invitation_concurrency`, `test_sessions_concurrency`, `test_units_load_concurrency`, `test_coefficient_update_concurrency`, `test_tolerance_concurrency`, `test_rules_change_concurrency`, `test_items_isolation_and_concurrency`, `test_notice_concurrency`, `test_send_slots_concurrency`, `test_job_queue_concurrency`. Un test que sigue en verde sin su candado no prueba nada: se reescribe (skill `concurrency-test`). Los cuatro ya verificados el 2026-12-08 (login, último administrador, candado de unidad, candado de dirección) no se repiten.

## Cómo iteramos

1. Se ejecuta la fase y se lista lo que falla.
2. Cada fallo se clasifica: **bug del producto** (se corrige el código y se añade la prueba de integración que faltaba), **prueba mal escrita** (se corrige la prueba) o **decisión de negocio ausente** (se pregunta al autor, en español, con valores por defecto).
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

## Aceptación (lo que falta)

- [x] Fases 1–3, G y R1–R4 en verde: 44 pasan (2026-12-11).
- [ ] R5 y las fases 4 y 5 con sus IDs en verde en local, con la salida real de `just e2e`.
- [ ] Línea base de velocidad registrada y presupuestos fijados con el autor.
- [ ] Gate `e2e` en el clasificador con su prueba, y job `e2e` en CI, comprobados con un PR de solo documentación (no corre) y uno de `src/` (corre).
- [ ] Fase 7: los 10 tests `(C)` fallan sin su candado.
- [ ] `just check-changed` en verde, sin gates omitidos.
- [ ] `ROADMAP.md` (ítem de la ronda completa), `CLAUDE.md` (comandos) y `README.md` actualizados **solo después** del merge con CI en verde.
