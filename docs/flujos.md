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
| Asambleas (`assemblies`) | En parte: quién las lee, «mis unidades» y lo que consulta quien convoca |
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

## Asambleas

La regla de lectura está en `src/mi_conjunto/assemblies/CLAUDE.md`, «Reading rule». Las pruebas unitarias son de `tests/assemblies/unit/test_reading.py`; las consultas a PostgreSQL de «mis unidades» se prueban en `test_readings.py`.

| ID | Quién | Qué hace | Qué debe pasar | Nivel | Prueba |
| --- | --- | --- | --- | --- | --- |
| ASA-01 | Propietario o quien convoca | Ve las asambleas | Las ve todas, la más reciente primero | Unitaria | `test_an_owner_and_whoever_convenes_read_every_assembly` |
| ASA-02 | Apoderado que no es propietario | Ve las asambleas | Solo la de su poder; otra responde igual que una que no existe | Unitaria | `test_a_holder_who_owns_nothing_reads_only_the_assembly_of_the_proxy` |
| ASA-03 | Apoderado con el poder revocado o anulado, o cuyo poderdante ya no es propietario | Ve la asamblea | Deja de verla de inmediato | Unitaria | `test_a_proxy_that_stopped_counting_stops_reading_at_once` |
| ASA-04 | Portería u otro miembro sin unidad | Ve las asambleas | 403 en todas las lecturas | Integración | `test_refusals.py`, `test_staff_without_a_unit_is_told_so_on_every_read` |
| ASA-05 | Persona de otro conjunto | Ve una asamblea | Responde igual que una que no existe | Integración | `test_convene.py`, `test_another_communitys_assembly_answers_like_a_missing_one` |
| ASA-06 | Propietario o apoderado | Ve sus unidades antes de abrir | El coeficiente de hoy; si puede votar aún no está decidido | Unitaria | `test_my_units_before_the_opening_show_todays_coefficient_and_no_decision` |
| ASA-07 | Propietario o apoderado | Ve sus unidades con la asamblea abierta | Lo que se copió al abrir y su asistencia, aunque la registrara otra persona | Unitaria | `test_my_units_after_the_opening_show_what_was_copied_and_the_attendance` |
| ASA-08 | Copropietario con poder del otro | Ve sus unidades | La unidad sale una vez, como propia | Unitaria | `test_a_unit_owned_and_also_represented_is_one_row_as_its_owner` |
| ASA-09 | Quien lee una asamblea | Ve el plazo y las reglas | Las vigentes hasta que abre; después, las que se copiaron | Unitaria | `test_the_terms_follow_the_rules_until_the_opening_freezes_them` |
| ASA-10 | Apoderado | Recibe un poder, asiste, vota y ve el resultado | Lee solo esa asamblea en cada paso, también después del cierre | A mano (2026-12-29) | Recorrido por HTTP contra PostgreSQL |

Lo que consulta quien convoca. La regla está en «B1, B5 (convener) and B6 (convener)». Las pruebas unitarias son de `tests/assemblies/unit/test_convener_view.py`; las consultas a PostgreSQL se prueban en `test_readings.py`.

| ID | Quién | Qué hace | Qué debe pasar | Nivel | Prueba |
| --- | --- | --- | --- | --- | --- |
| ASA-11 | Quien convoca | Ve el quórum mientras llega la gente | Con la mitad exacta no hay quórum; con el coeficiente mínimo por encima, sí. Una unidad con deuda suma | Unitaria | `test_exactly_half_is_no_quorum_and_the_smallest_coefficient_above_is` |
| ASA-12 | Dos propietarios de una unidad | Registran su asistencia | La unidad suma una sola vez al quórum | Integración | `test_readings.py`, `test_the_convener_reads_the_units_present_from_what_the_opening_copied` |
| ASA-13 | Quien convoca | Ve el quórum de una asamblea sin abrir, cancelada o cerrada | 409 si no abrió; si ya cerró, lo sigue viendo | Unitaria | `test_the_quorum_is_read_once_opened_and_also_after_closing` |
| ASA-14 | Quien convoca y administra unidades | Ve qué unidades presentes no votan | Solo las presentes, sin decir por qué | Unitaria | `test_the_units_not_voting_are_the_present_ones_only` |
| ASA-15 | Quien tiene solo uno de los dos permisos | Ve qué unidades presentes no votan | 403 | Unitaria | `test_who_may_ask_for_each_reading` |
| ASA-16 | Quien convoca | Revisa si la asamblea puede abrir | Cada comprobación coincide con lo que respondería al abrir | Unitaria | `test_the_check_says_what_opening_would_answer` |
| ASA-17 | Quien convoca | Revisa una asamblea que ya abrió, cerró o se canceló | 409 | Unitaria | `test_only_an_assembly_waiting_to_open_is_checked` |
| ASA-18 | Quien convoca | Ve las unidades de la asamblea | Las del conjunto hasta que abre; después, solo las que se copiaron | Unitaria | `test_a_unit_loaded_after_the_opening_is_not_one_of_the_assembly` |
| ASA-19 | Quien convoca | Pregunta desde qué fecha puede convocar | La primera fecha que la convocatoria acepta | Unitaria | `test_the_earliest_date_is_the_first_one_convening_accepts` |
| ASA-20 | Quien no puede convocar | Pide cualquiera de estas consultas | 403 | Unitaria | `test_who_may_ask_for_each_reading` |
| ASA-21 | Persona de otro conjunto | Pide «mis unidades», el quórum, las unidades que no votan o las de la asamblea | Responde igual que si la asamblea no existiera | Integración | `test_readings.py`, `test_another_communitys_assembly_reads_like_a_missing_one` |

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
