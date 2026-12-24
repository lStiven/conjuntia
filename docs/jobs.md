# Los jobs, desde las bases

Qué son los trabajos en segundo plano de Mi Conjunto, cómo funcionan hoy y qué se propone para producción. No hace falta conocer el tema para leerlo.

Las reglas exactas están en [`shared/CLAUDE.md`](../src/mi_conjunto/shared/CLAUDE.md); si algo no coincide, manda ese documento. Lo marcado como **propuesta** no está aprobado ni construido (2026-12-24).

## La idea

Piensa en un restaurante. El mesero anota el pedido, lo cuelga en el riel y sigue atendiendo; no espera en la cocina. Un cocinero toma el papel y prepara el plato.

| Restaurante | Mi Conjunto |
| --- | --- |
| Mesero | La API |
| Papel con el pedido | El job: una tarea pendiente, como enviar un correo |
| Riel | La cola: la tabla `shared.job` de PostgreSQL |
| Cocinero | El worker: el código que toma jobs y los ejecuta |

Así la persona recibe su respuesta enseguida, y si un servicio externo falla, la tarea se reintenta sin que ella vea un error.

## Ejemplo: entra un visitante

1. El portero registra la entrada.
2. La API guarda en una sola transacción el movimiento y el job "copiar a DynamoDB", y responde. Quedan los dos o ninguno.
3. El worker encuentra el job y lo reserva.
4. Copia el movimiento a DynamoDB, de donde leen las pantallas de portería, y marca el job como `done`.

## Qué jobs hay

| Job | Qué hace | Cuándo |
| --- | --- | --- |
| `gatehouse.ship_gate_event` | Copia un movimiento de portería a DynamoDB | Con cada movimiento |
| `identity.invitation_email` | Envía el correo de una invitación | Con cada invitación |
| `notifications.send_email` | Envía el correo de una notificación | Con cada correo |
| `assemblies.generate_minutes` | Genera el acta de una asamblea | Cuando hace falta el acta |
| `gatehouse.requeue_stale_events` | Vuelve a encolar movimientos sin entregar | Recurrente |
| `residents.announce_expiry` | Anuncia vencimientos de arriendos | Recurrente |
| `identity.purge_login_attempts` | Borra intentos de login viejos | Recurrente |
| `identity.purge_refresh_tokens` | Borra sesiones terminadas hace tiempo | Recurrente |

Un job recurrente programa su siguiente ejecución al terminar.

## Cómo se sabe qué falta por hacer

Cada job está en uno de tres estados: `pending` (pendiente), `done` (terminado) o `failed` (no se pudo). El worker solo busca los pendientes cuya hora ya llegó (`run_after`).

Al reservar uno, suma 1 a sus intentos y mueve su hora 5 minutos adelante. Durante ese tiempo nadie más lo ve.

## Por qué dos workers no toman el mismo job

Lo garantiza PostgreSQL con `FOR UPDATE SKIP LOCKED`: quien toma una fila la bloquea, y los demás la saltan y toman la siguiente. Un `if` en el código no bastaría, porque dos workers podrían leer "pendiente" a la vez.

Mientras el job se ejecuta, su fila sigue bloqueada. Por eso tampoco lo toma otro si tarda más de 5 minutos.

## Qué pasa cuando algo falla

| Qué pasó | Resultado |
| --- | --- |
| Fallo temporal, como DynamoDB sin responder | Se revierte lo hecho en PostgreSQL y se reintenta tras cerca de 1, 2, 4 y 8 minutos |
| Quinto intento fallido | Queda en `failed`, con el error guardado |
| Error permanente, como un correo inválido | Queda en `failed` de inmediato |
| El worker muere a mitad | El job reaparece al vencer los 5 minutos; ese intento cuenta |

Un job en `failed` no se reintenta solo. La excepción es portería: un job recurrente vuelve a encolar los movimientos que llevan más de 30 minutos sin entregarse.

## Idempotencia: que repetir no haga daño

Si el worker envía un correo y muere antes de marcar `done`, el job se ejecuta otra vez. Un job puede repetirse, así que repetirlo debe dejar el mismo resultado que hacerlo una vez:

- **PostgreSQL:** los cambios se guardan junto con el `done`, o no se guardan.
- **Portería en DynamoDB:** solo escribe si ese movimiento no existe.
- **Correos:** se envía el id del job como clave para que el proveedor reconozca el repetido. Hoy el proveedor es simulado; el real debe aceptar esa clave (requisito de M15).

Antes de crear un job nuevo, responde: **¿qué pasa si se ejecuta dos veces?**

## Quién ejecuta los jobs

**En desarrollo:** `just api-dev` inicia un script que los ejecuta cada 3 segundos. Si levantas la API de otra forma, usa también `just jobs-dev`; sin él, los movimientos no llegan a las pantallas de portería.

**En producción, según el diseño aprobado:** un cron externo llama cada minuto a `POST /internal/jobs/run`, y cada llamada trabaja unos 20 segundos. Aún no hay nada desplegado.

## Propuesta: dos carriles y un worker permanente

**El problema.** Todos los conjuntos comparten una sola fila por orden de llegada, y los correos salen a unos 9 por segundo. Si un conjunto envía 1.200 correos, la portería de otro espera más de 2 minutos con un worker continuo, y unos 7 con el cron.

**Dos carriles:**

- **Urgente:** portería e invitaciones.
- **Masivo:** todo lo demás.

Cada uno se atiende aparte, así que un envío masivo no frena la portería.

**Un worker permanente,** con el mismo código que la API y otro comando de arranque:

```text
repetir siempre, en cada carril:
    tomar el siguiente job pendiente
    si hay uno  -> ejecutarlo
    si no hay   -> esperar 1 o 2 segundos
```

**¿Satura la base?** No debería: son unas 2 consultas pequeñas por segundo, con un índice que solo contiene los pendientes. La pausa es lo que lo hace liviano.

**Alertas:** un job urgente con más de 1 minuto de espera, cualquier job en `failed` y un worker detenido.

## Propuesta: dónde desplegar

AWS, con la API y el worker como dos servicios de ECS Fargate a partir de la misma imagen, la base en RDS y la web en S3 con CloudFront. ECS reinicia lo que se cae.

El costo estimado es de 55 a 80 USD al mes, sin alta disponibilidad. Es una cifra de memoria: hay que confirmarla en la calculadora de AWS.

| Alternativa | A favor | En contra |
| --- | --- | --- |
| Una EC2 con Docker | Más barata | La administras tú; si se cae, se cae todo |
| Lambda con SQS como aviso | Pago por uso; sin worker encendido | Más piezas; hay que controlar las conexiones a la base |
| Cron cada minuto | Ya está diseñado; muy simple | La portería puede tardar un minuto o más |

**¿Por qué no guardar los jobs en SQS?** Porque SQS no participa en la transacción de PostgreSQL: un movimiento podría quedar guardado sin su job, o al revés. Evitarlo exige conservar una tabla de pendientes, que es lo que ya hay.

## Decisiones pendientes

1. ¿Se aprueban los dos carriles? Sirven con cualquier opción de despliegue.
2. ¿Se aprueba el worker permanente? Implica pagar un proceso y una base siempre encendidos.
3. ¿AWS con Fargate, u otra alternativa?
4. ¿La reserva del carril urgente debe durar menos de 5 minutos?
5. ¿Los jobs terminados se archivan o se borran algún día? Hoy la regla es no borrarlos.
