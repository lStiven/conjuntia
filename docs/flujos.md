# Flujos y sus pruebas

Qué puede hacer cada persona en la app, qué debe pasar y qué prueba lo demuestra.

Este archivo no define reglas de negocio: están en el `CLAUDE.md` de cada módulo. Si un flujo las contradice, se corrige el flujo.

## Estado

Mientras un módulo diga «Pendiente», sus flujos no están documentados aquí, aunque tengan pruebas. El avance se sigue en el issue [#85](https://github.com/lStiven/conjuntia/issues/85).

| Módulo | Flujos |
| --- | --- |
| Ingreso y sesión (`identity`) | Pendiente |
| Conjuntos, unidades y reglas (`communities`) | En parte: buscar unidades, y crearlas o cambiar sus coeficientes con un archivo |
| Residentes y roles (`residents`) | En parte: la ficha de una unidad |
| Estado de cuenta (`account_status`) | En parte: llegar al estado de cuenta de una unidad, y registrar o cerrar pendientes con un archivo |
| Portería, visitantes y paquetes (`gatehouse`) | Pendiente |
| Notificaciones y cola de trabajos (`notifications`, `shared`) | Pendiente |
| Asambleas (`assemblies`) | En parte: quién las lee, «mis unidades», lo que consulta quien convoca y los poderes |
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

## Conjuntos, unidades y reglas

Las reglas están en `src/mi_conjunto/communities/CLAUDE.md`, «Units load» y «Coefficient updates». Las pruebas de pantalla son de `web/src/features/communities/UnitsPage.test.tsx`.

| ID | Quién | Qué hace | Qué debe pasar | Nivel | Prueba |
| --- | --- | --- | --- | --- | --- |
| CON-01 | Administración | Filtra las unidades por torre y por lo que escribe | La lista se reduce y dice cuántas quedan; el total sigue siendo el del conjunto | Pantalla | `narrows by tower and by what is typed, and keeps the community's total` |
| CON-02 | Administración | Busca y ninguna unidad coincide | Dice cómo se escriben las unidades del conjunto y ofrece ver todas | Pantalla | `says how the units are written here when nothing matches, and brings them all back` |
| CON-08 | Administración | Recorre la lista de unidades | Ve una página a la vez, en orden; cada búsqueda empieza en la primera | Pantalla | `shows a page at a time, in order, and starts over with each search` |
| CON-09 | Administración | Busca en una torre una unidad que está en otra | Lo dice y ofrece buscar en todas | Pantalla | `says when the unit is in another tower, and looks in all of them` |

Crear unidades o cambiar coeficientes con un archivo CSV. Las pruebas son de `web/src/features/communities/UnitsFiles.test.tsx`; las reglas por fila se prueban en `unitsCsv.test.ts` y la lectura del archivo en `web/src/components/csv-card/csv.test.ts`.

| ID | Quién | Qué hace | Qué debe pasar | Nivel | Prueba |
| --- | --- | --- | --- | --- | --- |
| CON-03 | Administración | Cambia coeficientes con un archivo | Antes de enviar ve el valor de hoy, el nuevo y el total que quedaría; después, cuántos cambiaron, y la lista se actualiza | Pantalla | `shows the old and new values, sends the file and reads the list again` |
| CON-04 | Administración | Elige un archivo con una unidad que no existe | Dice la fila y el motivo, y no envía nada | Pantalla | `names the units that do not exist, and sends nothing` |
| CON-05 | Administración | Envía coeficientes que suman más que el límite | No cambia ninguno y dice cuál sería el total | Pantalla | `explains a total above the limit, and reads the list again` |
| CON-06 | Persona sin permiso | Cambia coeficientes con un archivo | 403, y la pantalla lo dice | Pantalla | `says who may not change them` |
| CON-07 | Administración | Crea una torre nueva cuando el conjunto ya suma 100 % | Se le indica bajar primero los coeficientes actuales, antes de enviar y si el sistema la rechaza | Pantalla | `says to lower the current coefficients first, before and after sending` |
| CON-14 | Administración | Crea unidades con un archivo | Ve cuántas son nuevas y el total antes de enviar; después, el resultado y la lista al día | Pantalla | `shows what the file would do, sends it as it is, and reads the list again` |
| CON-15 | Administración | Usa un archivo guardado por un Excel en español (punto y coma, coma decimal) | La app lo convierte y el sistema lo lee | Pantalla | `sends the semicolons and decimal commas of a Spanish Excel as the backend reads them` |
| CON-16 | Administración | Elige un archivo con errores y luego el corregido | Cada error dice su fila y cómo arreglarlo; no se envía nada hasta que el archivo esté bien | Pantalla | `tells the errors by row before sending, and takes the corrected file` |
| CON-17 | Administración | Crea unidades que ya existen | No hay nada que enviar, y lo dice | Pantalla | `offers nothing to send when every unit exists` |
| CON-18 | Dos personas | Crean las mismas unidades a la vez | A la segunda le dice que ya existían | Pantalla | `says when somebody created them first` |
| CON-19 | Administración | Oprime dos veces el botón de enviar | Se envía una sola vez | Pantalla | `keeps the focus while sending, ignores a second press and takes no other file` |
| CON-20 | Administración | Envía el archivo sin red | Lo dice, y puede intentarlo otra vez | Pantalla | `says the server could not be reached` |
| CON-21 | Administración | Se le vence la sesión al enviar | Lo dice y lleva a ingresar | Pantalla | `offers to sign in again, and not to retry, when the session ended` |
| CON-22 | Administración | Descarga la plantilla de coeficientes | Trae todas las unidades con su valor de hoy; si se sube igual, no hay nada que cambiar | Pantalla | `has every unit to change its coefficient, and comes back with nothing to change` |

Buscar una unidad desde Inicio, Residentes o Estado de cuenta. Las pruebas son de `web/src/features/communities/UnitFinder.test.tsx`.

| ID | Quién | Qué hace | Qué debe pasar | Nivel | Prueba |
| --- | --- | --- | --- | --- | --- |
| CON-10 | Administración | Toca el campo sin saber cómo se llaman las torres | Ve las torres y los apartamentos que hay, y elige uno | Pantalla | `shows what there is when the field is pressed, not before, and links each unit` |
| CON-11 | Administración | Escribe la unidad completa y oprime Enter | Abre esa, aunque otras empiecen igual | Pantalla | `opens the unit typed whole although others start like it` |
| CON-12 | Administración | Oprime Enter cuando coinciden varias | No abre ninguna | Pantalla | `does not guess with Enter while several units match` |
| CON-13 | Administración, en el celular | Abre el buscador y elige una unidad | Se abre a pantalla completa y se cierra al elegir | Pantalla | `closes with the unit chosen, by pressing it or with Enter` |

## Residentes y roles

La ficha de una unidad. Las reglas están en `src/mi_conjunto/residents/CLAUDE.md`. Las pruebas son de `web/src/features/people/UnitDetailPage.test.tsx`.

| ID | Quién | Qué hace | Qué debe pasar | Nivel | Prueba |
| --- | --- | --- | --- | --- | --- |
| RES-01 | Administración | Abre una unidad que está al día | Lo dice bajo el nombre de la unidad | Pantalla | `says the unit is up to date` |
| RES-02 | Administración | Abre una unidad con pendientes | Lo dice y lleva a su estado de cuenta | Pantalla | `says the unit owes something, and leads to it` |
| RES-03 | Administración | Abre una unidad y no se pudo consultar si está al día | Lo dice; nunca la da por al día | Pantalla | `never says a unit is up to date when it could not be known` |
| RES-04 | Administración | Toca a una persona de la unidad | Se abren sus datos y lo que se puede hacer con ella | Pantalla | `keeps what can be done with a person closed until their row is pressed` |

## Estado de cuenta

Las reglas están en `src/mi_conjunto/account_status/CLAUDE.md`. Las pruebas son de `web/src/features/account-status/AccountStatusPage.test.tsx`.

| ID | Quién | Qué hace | Qué debe pasar | Nivel | Prueba |
| --- | --- | --- | --- | --- | --- |
| CTA-01 | Administración | Busca una unidad y la elige | Ve sus pendientes | Pantalla | `looks a unit up and tells it has outstanding items` |
| CTA-02 | Administración | Llega desde la ficha de la unidad, o recarga | La unidad sigue elegida | Pantalla | `keeps the unit in the address, so it can be opened from its own page` |
| CTA-03 | Administración | Abre una dirección con una unidad que no es del conjunto | Dice que no está aquí | Pantalla | `says when the address names a unit that is not here` |

Registrar o cerrar muchos pendientes con un archivo CSV. Las pruebas son de `web/src/features/account-status/AccountStatusPage.test.tsx`; las reglas por fila se prueban en `itemsCsv.test.ts`.

| ID | Quién | Qué hace | Qué debe pasar | Nivel | Prueba |
| --- | --- | --- | --- | --- | --- |
| CTA-04 | Administración | Elige un archivo para registrar pendientes | Ve cuántos son y los primeros, con su tipo y su fecha, antes de enviar | Pantalla | `says what the file would record before sending it` |
| CTA-05 | Administración | Elige un archivo con errores | Cada error dice su fila; no se registra nada | Pantalla | `tells the errors of the file by row, and sends nothing` |
| CTA-06 | Administración | Usa un archivo guardado por un Excel en español | La app convierte los separadores y las fechas, y el sistema lo lee | Pantalla | `sends what a Spanish Excel saved as the backend reads it` |
| CTA-07 | Administración | Cierra pendientes con un archivo | Dice cuántos se cerraron y qué unidades no tenían nada abierto | Pantalla | `closes many items from a CSV and lists the units that had nothing open` |
| CTA-08 | Administración | Cierra sin decir el tipo | Antes de enviar advierte que se cierran todos y que no se deshace | Pantalla | `warns that closing is not undone, and says when nothing was open` |
| CTA-09 | Administración | Pierde la respuesta, recarga y envía el mismo archivo | No se registra ni se cierra dos veces | Pantalla | `%s: after a lost answer and a reload, the same file goes with the same key` |
| CTA-10 | Dos personas en el mismo navegador | Una sale y otra ingresa mientras se lee el archivo | No se envía con la cuenta de la otra | Pantalla | `never sends an upload when, while the file is read, %s` |
| CTA-11 | Administración | Sube la plantilla sin cambiarla | No cambia nada | Pantalla | `%s: gives a template with each kind, which changes nothing if it comes back untouched` |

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

El código de apoderado y los poderes. La regla está en «B2 and B3. Proxy code and names in the proxies». Las pruebas unitarias son de `tests/assemblies/unit/test_proxy_code.py`; las de integración, de `test_proxy_codes.py`, salvo ASA-33 y ASA-37, que son de `test_proxies.py`.

| ID | Quién | Qué hace | Qué debe pasar | Nivel | Prueba |
| --- | --- | --- | --- | --- | --- |
| ASA-22 | Residente | Pide su código de apoderado sin tener uno | Responde que no tiene y no se guarda nada | Integración | `test_a_resident_creates_their_code_and_changing_it_ends_the_earlier_one` |
| ASA-23 | Residente | Crea su código y después lo cambia | El anterior deja de servir de inmediato | Integración | `test_a_resident_creates_their_code_and_changing_it_ends_the_earlier_one` |
| ASA-24 | Portería, plataforma o alguien sin relación vigente con una unidad | Pide o crea un código | 403 si es miembro sin unidad; 404 si ya no es miembro | Integración | `test_only_someone_related_to_a_unit_has_a_code` |
| ASA-25 | Propietario | Escribe el código de un residente de otra unidad, con espacios y minúsculas | Ve el nombre, lo confirma y da el poder. El apoderado empieza a ver esa asamblea | Integración | `test_an_owner_names_with_the_code_a_resident_of_another_unit_who_then_reads_the_assembly` |
| ASA-26 | Propietario | Escribe un código desconocido, mal escrito, de otro conjunto o de alguien que ya no es residente | La misma respuesta en todos los casos, sin decir la causa. No se guarda nada | Integración | `test_a_code_that_names_nobody_here_answers_the_same_whatever_the_cause` |
| ASA-27 | Propietario | Escribe su propio código | 422 | Integración | `test_a_code_that_names_nobody_here_answers_the_same_whatever_the_cause` |
| ASA-28 | Propietario | Envía el código y el id a la vez, o ninguno | 422 | Integración | `test_naming_takes_exactly_one_of_the_code_and_the_id` |
| ASA-29 | Propietario | Nombra por id a alguien de su unidad, o a un vecino | A quien es de su unidad, sí; el id de un vecino responde igual que uno que no existe | Integración | `test_an_id_names_only_someone_of_the_same_unit` |
| ASA-30 | Quien no es propietario, incluido quien convoca | Consulta de quién es un código | 403 | Integración | `test_only_an_owner_looks_a_code_up` |
| ASA-31 | Propietario | Consulta un código cuando la asamblea ya abrió, cerró o se canceló | 409 | Unitaria | `test_a_code_is_looked_up_only_by_an_owner_and_while_proxies_are_granted` |
| ASA-32 | Quien convoca, propietarios y apoderado | Ven los poderes con nombres y unidad | Quien convoca, todos; un propietario, los de sus unidades desde que es dueño y el que esté vigente; el apoderado, los que tiene vigentes; los demás, ninguno | Integración | `test_each_person_reads_the_names_of_the_proxies_that_are_theirs` |
| ASA-33 | Tres propietarios | Nombran a la vez a la misma persona, con límite de dos | Quedan dos poderes y el tercero recibe 409 | Integración | `test_three_owners_naming_one_holder_at_once_with_a_limit_of_two_leave_two` |
| ASA-34 | Residente | Crea su código dos veces a la vez | Queda uno solo, el que lee después | Integración | `test_two_simultaneous_first_codes_of_one_person_leave_the_one_that_is_read_afterwards` |
| ASA-35 | Dos residentes | Reciben el mismo código a la vez | Cada uno termina con uno distinto | Integración | `test_two_people_drawing_the_same_code_at_once_end_with_different_ones` |
| ASA-36 | Propietario y apoderado | El código cambia mientras se usa | No se da el poder a nadie, y el código de la otra persona queda intacto | Integración | `test_a_code_changed_and_given_to_someone_else_while_it_is_used_names_nobody` |
| ASA-37 | Copropietario | Revoca el poder que dio el otro propietario | Queda revocado y registrado a su nombre | Integración | `test_a_co_owner_revokes_the_proxy_the_other_one_granted_and_is_recorded` |
| ASA-38 | Quien compra una unidad | Ve los poderes de una asamblea convocada antes de comprar | No ve los que dio el dueño anterior; quien convoca los sigue viendo todos | Integración | `test_who_buys_a_unit_does_not_read_the_proxies_of_who_sold_it` |
| ASA-39 | Propietario | Usa un código que ya dio un poder, también si ese poder se revocó | Responde como un código que no existe; el apoderado debe crear otro | Integración | `test_a_code_gives_one_proxy_and_only_granting_it_spends_it` |
| ASA-40 | Propietario | Consulta el nombre de un código, o lo usa y el poder se rechaza | El código sigue sirviendo | Integración | `test_a_code_gives_one_proxy_and_only_granting_it_spends_it` |
| ASA-41 | Residente | Tiene un código sin usar cuando abre una asamblea del conjunto | El código vence; uno creado después sirve para la siguiente | Integración | `test_a_code_nobody_used_ends_when_an_assembly_of_the_community_opens` |
| ASA-42 | Dos propietarios | Usan el mismo código a la vez | Queda un poder; el otro recibe la respuesta de un código que no existe | Integración | `test_two_owners_using_one_code_at_once_leave_one_proxy` |
| ASA-43 | Propietario y quien convoca | El código se usa justo cuando abre otra asamblea | Si la apertura queda primero, el código ya venció y no se da el poder | Integración | `test_a_code_read_before_an_assembly_opens_and_used_after_it_names_nobody` |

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
