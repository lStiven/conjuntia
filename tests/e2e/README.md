# Pruebas e2e

Recorren el sistema como lo haría un cliente real: HTTP contra un `uvicorn` en marcha, sobre PostgreSQL, y la web en un navegador. Verifican recorridos críticos, datos guardados, seguridad y velocidad.

No sustituyen a las pruebas de integración (`tests/<módulo>/integration`, que usan `TestClient` en proceso). Cubren lo que esas no pueden: red, cabeceras, cookies, proceso real, permisos de la base y navegador.

Detalle de cada prueba y de las fases: [`.claude/plans/e2e-tests.plan.md`](../../.claude/plans/e2e-tests.plan.md).

## Ejecutarlas

Requisitos: el dev container (Postgres y DynamoDB Local) y `.env` configurado.

```bash
just e2e                              # toda la suite
just e2e tests/e2e/api/test_smoke.py  # un archivo
just e2e tests/e2e -k login           # por nombre
```

- Es opt-in: la receta fija `E2E=1`. Sin esa variable, `just test` no recoge nada de esta carpeta.
- No forman parte de `just check` ni del pre-push.
- **No ejecutes dos corridas a la vez**, ni en dos sesiones: ambas recrean la misma base.
- Las pruebas de velocidad (cuando existan) se miden con Postgres sin otra carga.

## Cómo funcionan

1. La primera prueba recrea `<POSTGRES_DB>_e2e`, aplica los permisos (`scripts/app-role-grants.sql`) y todas las migraciones. No toca la base de desarrollo ni `_test`.
2. Arranca `uvicorn` en un puerto libre, con el rol de aplicación (sin `BYPASSRLS`), igual que en producción.
3. Los datos se crean por la API. Única excepción: la primera cuenta de administrador de plataforma, que se abre con los mismos casos de uso que `scripts/create_platform_admin.py`.
4. Cada prueba crea datos únicos (correo y NIT aleatorios): no depende de las filas de otra.
5. El rol propietario solo se usa para leer y comprobar lo que la API escribió.

Fixtures en `conftest.py`: `server`, `start_server` (otro servidor con ajustes propios, para resiliencia), `api` (cliente HTTP nuevo por prueba), `platform`, `community`. Ayudas en `helpers.py`: `fire_together` (peticiones simultáneas tras una barrera), `run_jobs`, `expect`.

## Qué cubre: plan por fases

Alcance: M0–M10 (identity, communities, residents, account_status, cola de trabajos, notificaciones, gatehouse). Cada fase se cierra con sus pruebas en verde antes de pasar a la siguiente.

| Fase | Contenido | IDs | Estado |
| --- | --- | --- | --- |
| 1 | Infraestructura: servidor real, base y tablas DynamoDB propias, semilla por API (administrador de conjunto, propietarios con cuenta), disparo concurrente | — | Hecha |
| 2 | Recorridos críticos: conjunto y unidades por CSV, invitación y login, sesiones, residentes, roles, cartera, reglas, cola de trabajos | J1–J12 | 13 pasan |
| 3 | Seguridad: aislamiento entre conjuntos, autenticación, fuerza bruta, cookie de sesión, CSRF, permisos, límites de entrada, inyección, fugas en logs | S1–S16 | 17 pasan |
| 4 | Datos (sin huérfanos ni duplicados, historia no borrada, RLS), concurrencia contra el servidor real y velocidad (latencia, consultas por petición) | D1–D5, C1–C4, P0–P5 | Pendiente |
| 5 | Web con Playwright: landing, login, `/inicio`, cerrar sesión, ruta protegida, renovación de sesión, accesibilidad | W1–W7 | Pendiente |
| 6 | CI por PR: gate `e2e` en el clasificador y job en el workflow | — | Pendiente |
| 7 | Verificación de los 10 tests `(C)` del ROADMAP: quitar el candado y confirmar que el test falla | — | Pendiente |
| G | Gatehouse (M10): QR, pases, paquetes, (C) por red, aislamiento, borrado, registro en DynamoDB | — | 8 pasan |
| R | Resiliencia: DynamoDB caído, conexiones cortadas, reinicio, ejecutores de cola simultáneos | R1–R4 | Pasan |

Los IDs y lo que verifica cada uno están en el plan detallado.

## Qué no cubre

- **Pantallas de la web que aún no existen:** solo hay landing, login e `/inicio`.
- **Correo real:** el proveedor es simulado y vive en la memoria del servidor; las pruebas no leen correos.
- **Producción y hosting:** M15.
- **Lógica de dominio ya cubierta por pruebas unitarias o de integración:** no se repite.

## Estado actual

- Probado (2026-12-09): `just e2e` da 44 pasan en unos 37 s, igual en dos corridas seguidas. Sin `E2E=1` no se recoge ninguna. `ruff` y `pyright` pasan sobre `tests/e2e` (`mypy` del gate solo cubre `src`).
- No probado: las fases 4 a 7 de la tabla, y R5.
- Presupuesto de login: todo sale de 127.0.0.1, que admite 20 fallos en 15 minutos. La suite gasta 8; una prueba nueva de fuerza bruta debe ser pequeña.
- Los presupuestos de latencia **no están fijados**: se fijan tras medir una línea base.

## CI (pendiente)

Decisión del autor: las e2e correrán por PR, solo si el cambio puede afectarlas (`src/`, `migrations/`, scripts de roles, dependencias, `openapi.json`, `web/`, `tests/e2e/`). Documentación y otros tests no las activan. Requiere un gate nuevo en `scripts/changed-areas.sh` y un job `e2e` en `.github/workflows/ci.yml`. Nada de esto existe todavía.

## Reglas para añadir pruebas

- Todo dato se crea por la API; nada de SQL con el rol propietario salvo para verificar.
- Esperas por condición, nunca `sleep` fijo.
- Datos sintéticos; nunca se imprimen contraseñas, tokens ni documentos.
- Una prueba que falla se corrige o se explica; no se quita ni se relaja para ponerla en verde.
