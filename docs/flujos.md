# Flujos y sus pruebas

Qué puede hacer cada persona en la app, qué debe pasar y qué prueba lo demuestra.

Este archivo no define reglas de negocio: están en el `CLAUDE.md` de cada módulo. Si un flujo las contradice, se corrige el flujo.

## Estado

Mientras un módulo diga «Pendiente», sus flujos no están documentados aquí, aunque tengan pruebas. El avance se sigue en el issue [#85](https://github.com/lStiven/conjuntia/issues/85).

| Módulo | Flujos |
| --- | --- |
| Ingreso y sesión (`identity`) | Pendiente |
| Conjuntos, unidades y reglas (`communities`) | Pendiente |
| Residentes y roles (`residents`) | Pendiente |
| Estado de cuenta (`account_status`) | Pendiente |
| Portería, visitantes y paquetes (`gatehouse`) | Pendiente |
| Notificaciones y cola de trabajos (`notifications`, `shared`) | Pendiente |
| Asambleas (`assemblies`) | Pendiente |
| Sorteos, reservas y solicitudes (`lottery`, `reservations`, `service_requests`) | Módulos sin construir |

## Formato

Cada módulo tiene una sección, con una tabla por flujo:

| ID | Quién | Qué hace | Qué debe pasar | Nivel | Prueba |
| --- | --- | --- | --- | --- | --- |

- **ID:** prefijo del módulo y número, por ejemplo `POR-01`. No se reutiliza ni se renumera.
- **Nivel:** unitaria, integración, pantalla, e2e o a mano. Se usa el más barato que demuestre el caso.
- **Prueba:** archivo y nombre de la prueba, comprobado al leer su código. `FALTA` si no existe. `NO SE PRUEBA`, con motivo y fecha, si se descarta.

Cada flujo cubre:

1. El camino normal.
2. Las razones por las que se rechaza.
3. Quién no puede hacerlo, incluida la gente de otro conjunto.
4. Las fallas a la mitad: sin red, sesión vencida o un servicio caído.
5. Dos personas que lo hacen a la vez.
6. Si tiene pantalla: cargando, vacía, con error y al recargar.

## Cuándo usar una e2e

Un caso lleva una prueba de punta a punta (e2e) cuando se cumplen las dos condiciones:

- Si se rompe, alguien no puede completar su tarea.
- Las pruebas más pequeñas no lo detectarían.

La guía es de uno a tres recorridos por módulo.

## Mantenimiento

- Un cambio que agrega o modifica un flujo actualiza este archivo en la misma PR.
- Un error encontrado al usar la app agrega su caso y una prueba que falla antes de corregirlo.
- Una prueba se elimina por repetida solo si las que quedan cubren el mismo caso y detectan los mismos errores.
- Un `FALTA` que no se resuelve en la misma PR tiene un issue. El registro de pendientes se explica en [ROADMAP.md](../ROADMAP.md#pending-work).
