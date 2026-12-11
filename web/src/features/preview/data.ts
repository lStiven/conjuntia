import type { PreviewCard, PreviewScreenData } from "./types";

/*
 * Example data for the sections that are not connected yet, drawn from the sketch
 * "MC · 1 Boceto · Panel interno" and, for the phase 1 screens, the approved "MC · 5 Mockup ·
 * Fase 1". Every name, number and date is fictional. It is never sent to the backend, never
 * mixed with real data and always shown under the preview banner or an "Ejemplo" tag (decided
 * 2026-12-11 at the author's request, see web/CLAUDE.md). It shows nothing the module
 * CLAUDE.md files do not allow the person who sees it.
 */

/** A phase 1 screen: its mockup is approved and it comes next. */
const PHASE_ONE =
  "El servicio ya existe en el sistema; esta pantalla se conecta en la fase 1 del panel.";
/** The backend is built, the screen has no date yet (the web roadmap lists only phase 1). */
const LATER = "El servicio ya existe en el sistema; esta pantalla aún no tiene fecha.";

export const COMMUNITY_PREVIEWS = {
  personas: {
    title: "Residentes",
    intro: "Propietarios, arrendatarios y núcleo familiar de cada unidad.",
    when: PHASE_ONE,
    actions: ["Invitar residente"],
    cards: [
      {
        kind: "people",
        title: "Torre 2, apto 504",
        span: "full",
        groups: [
          {
            title: "Propietarios",
            note: "2 de 2",
            people: [
              {
                initials: "CG",
                name: "Carlos Gómez",
                role: "Propietario",
                pill: { tone: "ok", text: "Cuenta activa" },
              },
              {
                initials: "AR",
                name: "Ana Ruiz",
                role: "Propietaria",
                pill: { tone: "ok", text: "Cuenta activa" },
              },
            ],
          },
          {
            title: "Núcleo familiar",
            note: "3 de 4 personas. Entran por portería sin autorización",
            people: [
              {
                initials: "LG",
                name: "Luis Gómez",
                role: "Hijo, 19 años",
                pill: { tone: "ok", text: "Cuenta activa" },
              },
              {
                initials: "SG",
                name: "Sofía Gómez",
                role: "Hija, 9 años",
                pill: { tone: "info", text: "Menor, sin cuenta" },
              },
              {
                initials: "MR",
                name: "Marta Ruiz",
                role: "Suegra",
                pill: { tone: "warn", text: "Invitación pendiente" },
              },
            ],
          },
        ],
      },
      {
        kind: "rows",
        title: "Invitaciones sin activar",
        span: "wide",
        rows: [
          {
            title: "Diana Castro",
            sub: "Torre 1, apto 302. Enviada hace 2 días",
            pill: { tone: "bad", text: "Vence hoy" },
            action: "Reenviar",
          },
          {
            title: "Jorge Medina",
            sub: "Torre 3, apto 1201. Enviada ayer",
            pill: { tone: "warn", text: "Vence mañana" },
            action: "Reenviar",
          },
        ],
        note: "Las invitaciones vencen a las 72 horas.",
      },
      {
        kind: "stat",
        title: "Cuentas activas",
        span: "narrow",
        figure: "412",
        unit: "de 531 personas",
        sub: "14 invitaciones sin activar",
        meter: "77.6%",
      },
    ],
  },
  roles: {
    title: "Roles",
    intro: "Quién puede hacer qué en el conjunto, de forma permanente o hasta una fecha.",
    when: PHASE_ONE,
    actions: ["Crear rol", "Asignar rol"],
    cards: [
      {
        kind: "table",
        title: "Roles del conjunto",
        span: "wide",
        caption: "Roles y sus permisos",
        columns: [{ label: "Rol" }, { label: "Permisos" }, { label: "Personas", numeric: true }],
        rows: [
          ["Administración", "Todos", "2"],
          ["Consejo de administración", "Convocar asambleas", "5"],
          ["Vigilancia", "Operar la portería", "6"],
          ["Mantenimiento", "Atender solicitudes", "3"],
        ],
      },
      {
        kind: "rows",
        title: "Asignaciones recientes",
        span: "narrow",
        rows: [
          {
            title: "Laura Pérez",
            sub: "Administración, permanente",
            pill: { tone: "ok", text: "Vigente" },
          },
          {
            title: "Andrés Silva",
            sub: "Vigilancia, hasta el 31 de diciembre",
            pill: { tone: "ok", text: "Vigente" },
          },
          {
            title: "Paola Díaz",
            sub: "Consejo, terminó el 30 de noviembre",
            pill: { tone: "info", text: "Terminada" },
          },
        ],
      },
    ],
  },
  reglas: {
    title: "Reglas del conjunto",
    intro: "Cada cambio queda registrado con quién, cuándo, el valor anterior y el nuevo.",
    when: PHASE_ONE,
    cards: [
      {
        kind: "rows",
        title: "Reglas vigentes",
        span: "wide",
        aside: "Valores de ejemplo",
        rows: [
          {
            title: "Poderes por persona",
            sub: "Cuántos propietarios puede representar una persona en una asamblea",
            action: "2",
          },
          {
            title: "Días de aviso de una asamblea",
            sub: "Mínimo antes de la fecha de la reunión",
            action: "15",
          },
          {
            title: "Duración del pase temporal",
            sub: "Para visitas de varios días",
            action: "2 días",
          },
          { title: "Frecuencia del sorteo de parqueaderos", action: "Anual" },
          {
            title: "Tolerancia del total de coeficientes",
            sub: "Margen frente a 100 % por redondeos del reglamento",
            action: "±0,05 %",
          },
        ],
      },
      {
        kind: "feed",
        title: "Historial de cambios",
        span: "narrow",
        items: [
          {
            time: "10:12 a. m.",
            who: "Laura Pérez",
            text: "cambió los días de aviso de una asamblea de 15 a 20.",
          },
          {
            time: "28 nov.",
            who: "Laura Pérez",
            text: "cambió el coeficiente de torre 2 apto 504 de 0,410000 % a 0,412000 %.",
          },
          { time: "28 nov.", who: "Laura Pérez", text: "cargó 62 unidades de la torre 3." },
        ],
      },
    ],
  },
  "estado-de-cuenta": {
    title: "Estado de cuenta",
    intro: "Qué unidades están al día. Los pagos no se hacen en esta aplicación.",
    when: PHASE_ONE,
    actions: ["Marcar pendiente", "Cargar CSV"],
    cards: [
      {
        kind: "stat",
        title: "Unidades al día",
        span: "narrow",
        figure: "201",
        unit: "de 248",
        sub: "Actualizado por la administración hoy a las 6:00 p. m.",
        split: { good: 201, owed: 47 },
        keys: ["201 al día", "47 con pendientes"],
      },
      {
        kind: "table",
        title: "Unidades con pendientes",
        span: "wide",
        caption: "Unidades con pendientes",
        columns: [
          { label: "Unidad" },
          { label: "Concepto" },
          { label: "Desde" },
          { label: "Estado" },
        ],
        rows: [
          [
            "Torre 1, 103",
            "Cuota de administración",
            "1 nov.",
            { tone: "warn", text: "Pendiente" },
          ],
          ["Torre 4, 801", "Multa por ruido", "15 nov.", { tone: "warn", text: "Pendiente" }],
          ["Torre 2, 210", "Cuota de administración", "1 oct.", { tone: "bad", text: "En mora" }],
          [
            "Torre 3, 905",
            "Parqueadero de visitantes",
            "20 nov.",
            { tone: "warn", text: "Pendiente" },
          ],
        ],
      },
    ],
  },
  porteria: {
    title: "Portería",
    intro: "Entradas, salidas, paquetes y pases de visitante. El registro no se puede editar.",
    when: LATER,
    actions: ["Registrar entrada", "Recibir paquete"],
    cards: [
      {
        kind: "feed",
        title: "Movimientos de hoy",
        span: "wide",
        items: [
          {
            time: "6:42 p. m.",
            text: "Visitante autorizado",
            pill: { tone: "ok", text: "Entró" },
            sub: "Torre 3 apto 1201",
          },
          { time: "6:15 p. m.", text: "Paquete recibido", sub: "Torre 1 apto 302" },
          {
            time: "5:58 p. m.",
            text: "Código QR repetido",
            pill: { tone: "bad", text: "Rechazado" },
            sub: "Torre 4 apto 801",
          },
          {
            time: "5:20 p. m.",
            text: "Domicilio",
            pill: { tone: "ok", text: "Salió" },
            sub: "Torre 2 apto 504",
          },
        ],
      },
      {
        kind: "rows",
        title: "Paquetes sin entregar",
        span: "narrow",
        rows: [
          { title: "Torre 1, apto 302", sub: "Llegó a las 6:15 p. m.", action: "Entregar" },
          { title: "Torre 2, apto 504", sub: "Llegó ayer", action: "Entregar" },
          { title: "Torre 4, apto 1102", sub: "Llegó hace 3 días", action: "Entregar" },
        ],
        note: "Los residentes ya fueron avisados.",
      },
    ],
  },
  reservas: {
    title: "Reservas",
    intro: "Solicitudes de zonas comunes por aprobar. Dos reservas aprobadas nunca se cruzan.",
    when: "Llega con el hito M13 (reservas).",
    cards: [
      {
        kind: "rows",
        title: "Por aprobar",
        span: "wide",
        rows: [
          {
            title: "Salón social",
            sub: "Sábado 26 de diciembre, 2:00 a 6:00 p. m. Torre 2, apto 504",
            pill: { tone: "warn", text: "Choca con otra solicitud" },
            action: "Revisar",
          },
          {
            title: "Zona BBQ",
            sub: "Domingo 20 de diciembre, 6:30 p. m. Torre 1, apto 101",
            pill: { tone: "info", text: "Hace 2 días" },
            action: "Revisar",
          },
        ],
      },
      {
        kind: "rows",
        title: "Zonas comunes",
        span: "narrow",
        aside: "Reglas de ejemplo",
        rows: [
          { title: "Salón social", sub: "Hasta 4 horas, 2 reservas al mes" },
          { title: "Zona BBQ", sub: "Hasta las 11:00 p. m." },
          { title: "Cancha múltiple", sub: "Bloques de 1 hora" },
        ],
      },
    ],
  },
  solicitudes: {
    title: "Solicitudes",
    intro: "Daños y peticiones de los residentes, con su historial.",
    when: "Llega con el hito M14 (solicitudes).",
    cards: [
      {
        kind: "table",
        title: "Abiertas",
        span: "full",
        caption: "Solicitudes abiertas",
        columns: [
          { label: "Solicitud" },
          { label: "Unidad" },
          { label: "Responsable" },
          { label: "Estado" },
        ],
        rows: [
          [
            "Humedad en el baño",
            "Torre 2, 504",
            "Mantenimiento",
            { tone: "info", text: "En proceso" },
          ],
          [
            "Ruido después de las 10 p. m.",
            "Torre 3, 702",
            "Sin asignar",
            { tone: "warn", text: "Abierta" },
          ],
          [
            "Bombillo del pasillo, piso 5",
            "Torre 1, 501",
            "Mantenimiento",
            { tone: "ok", text: "Resuelta" },
          ],
          [
            "Filtración en el parqueadero",
            "Torre 4, sótano",
            "Sin asignar",
            { tone: "warn", text: "Abierta" },
          ],
        ],
      },
    ],
  },
  asambleas: {
    title: "Asambleas",
    intro: "Convocatoria, asistencia, quórum, poderes, votaciones y acta.",
    when: LATER,
    actions: ["Convocar asamblea"],
    cards: [
      {
        kind: "events",
        title: "Próximas",
        span: "wide",
        items: [
          {
            day: "19",
            month: "dic",
            title: "Asamblea ordinaria",
            sub: "Sábado, 9:00 a. m. 131 unidades confirmaron.",
            pill: { tone: "warn", text: "Falta completar el total cargado" },
          },
        ],
      },
      {
        kind: "stat",
        title: "Quórum esperado",
        span: "narrow",
        figure: "54,2",
        unit: "%",
        sub: "Del total cargado, con los poderes registrados",
        meter: "54.2%",
        callout: { tone: "ok", strong: "Hay quórum.", text: "Se necesita más de la mitad." },
      },
      {
        kind: "rows",
        title: "Anteriores",
        span: "full",
        rows: [
          {
            title: "Asamblea ordinaria 2025",
            sub: "Cerrada el 22 de marzo. 4 preguntas votadas",
            pill: { tone: "ok", text: "Acta lista" },
            action: "Descargar acta",
          },
        ],
      },
    ],
  },
  sorteo: {
    title: "Sorteo de parqueaderos",
    intro:
      "Participan las unidades al día en la hora de corte. El sorteo es verificable y corre una sola vez.",
    when: "Llega con el hito M12 (sorteo de parqueaderos).",
    cards: [
      {
        kind: "stat",
        title: "Inscritas",
        span: "narrow",
        figure: "62",
        unit: "unidades",
        sub: "Corte: lunes 14 de diciembre, 11:59 p. m.",
      },
      {
        kind: "table",
        title: "Último sorteo",
        span: "wide",
        caption: "Resultado del último sorteo",
        columns: [{ label: "Orden", numeric: true }, { label: "Unidad" }, { label: "Parqueadero" }],
        rows: [
          ["1", "Torre 2, 504", "P-27"],
          ["2", "Torre 1, 101", "P-03"],
          ["3", "Torre 4, 801", "P-41"],
          ["4", "Torre 3, 1201", "Lista de espera"],
        ],
      },
    ],
  },
  avisos: {
    title: "Avisos",
    intro: "Comunicados para todo el conjunto, una torre, unidades o personas.",
    when: "Llega con los avisos internos, aún sin hito asignado.",
    cards: [
      {
        kind: "form",
        title: "Nuevo aviso",
        span: "wide",
        fields: [
          { label: "Título", value: "Corte de agua en la torre 2" },
          {
            label: "Mensaje",
            value:
              "El martes 15 de diciembre, de 9:00 a. m. a 1:00 p. m., no habrá agua en la torre 2 por mantenimiento del tanque.",
            multiline: true,
          },
          { label: "Para", value: "Torre 2" },
        ],
        submit: "Publicar aviso",
      },
      {
        kind: "rows",
        title: "Publicados",
        span: "narrow",
        rows: [
          {
            title: "Corte de agua en la torre 2",
            sub: "Leído por 41 de 62 unidades",
            pill: { tone: "ok", text: "Visible" },
          },
          {
            title: "Horario de la zona BBQ en diciembre",
            sub: "Leído por 160 de 248 unidades",
            pill: { tone: "ok", text: "Visible" },
          },
          {
            title: "Reparación del ascensor, torre 4",
            sub: "Archivado el 20 de noviembre",
            pill: { tone: "info", text: "Archivado" },
          },
        ],
      },
    ],
  },
  "mi-unidad": {
    title: "Mi unidad",
    intro: "Tus visitantes, paquetes y movimientos en la portería.",
    when: LATER,
    actions: ["Invitar visitante"],
    cards: [
      {
        kind: "rows",
        title: "Pases de visitante",
        span: "wide",
        rows: [
          {
            title: "María Torres",
            sub: "Un solo ingreso. Vence hoy a las 11:59 p. m.",
            pill: { tone: "ok", text: "Vigente" },
            action: "Ver QR",
          },
          {
            title: "Juan Ramírez, plomería",
            sub: "Pase de 2 días. Vence el 13 de diciembre",
            pill: { tone: "ok", text: "Vigente" },
            action: "Ver QR",
          },
          {
            title: "Pedro Salas",
            sub: "Venció el 28 de noviembre",
            pill: { tone: "bad", text: "Vencido" },
            action: "Invitar de nuevo",
          },
        ],
      },
      {
        kind: "facts",
        title: "Tu unidad",
        span: "narrow",
        facts: [
          { term: "Ubicación", value: "Torre 2, apto 504" },
          { term: "Tu calidad", value: "Propietario" },
          { term: "Coeficiente", value: "0,41 %" },
        ],
      },
    ],
  },
  bandeja: {
    title: "Bandeja",
    intro: "Avisos de la administración para ti, para tu torre o para todo el conjunto.",
    when: "Llega con los avisos internos, aún sin hito asignado.",
    cards: [
      {
        kind: "rows",
        title: "Mensajes",
        span: "full",
        rows: [
          {
            title: "Corte de agua en la torre 2",
            sub: "Para tu torre. Hoy, 10:12 a. m.",
            pill: { tone: "warn", text: "Nuevo" },
          },
          {
            title: "Recordatorio: confirma tu asistencia a la asamblea",
            sub: "Solo para ti. Hoy, 8:00 a. m.",
            pill: { tone: "warn", text: "Nuevo" },
          },
          { title: "Convocatoria a la asamblea ordinaria", sub: "Para todo el conjunto. 27 nov." },
        ],
      },
    ],
  },
  // The resident's versions of sections staff see from the other side: only their own unit.
  "mi-estado-de-cuenta": {
    title: "Estado de cuenta",
    intro: "Si tu unidad está al día. Los pagos no se hacen en esta aplicación.",
    when: PHASE_ONE,
    cards: [
      {
        kind: "stat",
        title: "Hoy",
        span: "narrow",
        figure: "Al día",
        sub: "Tu unidad no tiene pendientes.",
      },
      {
        kind: "facts",
        title: "Tu unidad",
        span: "wide",
        facts: [
          { term: "Ubicación", value: "Torre 2, apto 504" },
          { term: "Tu calidad", value: "Propietario" },
          { term: "Coeficiente", value: "0,41 %" },
        ],
      },
      {
        kind: "rows",
        title: "Historial",
        span: "full",
        rows: [
          {
            title: "Cuota de administración de noviembre",
            sub: "Marcada al día el 5 de noviembre",
            pill: { tone: "ok", text: "Cerrado" },
          },
          {
            title: "Cuota de administración de octubre",
            sub: "Marcada al día el 4 de octubre",
            pill: { tone: "ok", text: "Cerrado" },
          },
        ],
      },
    ],
  },
  "mis-asambleas": {
    title: "Asambleas",
    intro: "Las asambleas a las que te convocan como propietario.",
    when: LATER,
    cards: [
      {
        kind: "events",
        title: "Próxima",
        span: "wide",
        items: [
          {
            day: "19",
            month: "dic",
            title: "Asamblea ordinaria",
            sub: "Sábado, 9:00 a. m. Votas con el coeficiente de tu unidad.",
          },
        ],
      },
      {
        kind: "rows",
        title: "Tu poder",
        span: "narrow",
        rows: [
          {
            title: "No has dado poder a nadie",
            sub: "Puedes darlo hasta que abra la asamblea.",
            action: "Dar poder",
          },
        ],
      },
      {
        kind: "rows",
        title: "Actas anteriores",
        span: "full",
        rows: [{ title: "Asamblea ordinaria 2025", sub: "Acta en PDF", action: "Abrir" }],
      },
    ],
  },
  "mi-sorteo": {
    title: "Sorteo de parqueaderos",
    intro: "La inscripción de tu unidad al sorteo de parqueaderos.",
    when: "Llega con el hito M12 (sorteo de parqueaderos).",
    cards: [
      {
        kind: "rows",
        title: "Tu inscripción",
        span: "wide",
        rows: [
          {
            title: "Torre 2, apto 504",
            sub: "Corte: lunes 14 de diciembre, 11:59 p. m.",
            pill: { tone: "ok", text: "Inscrita" },
          },
        ],
      },
    ],
  },
} as const satisfies Record<string, PreviewScreenData>;

export type CommunityPreviewSlug = keyof typeof COMMUNITY_PREVIEWS;

export const PLATFORM_PREVIEWS = {
  conjuntos: {
    title: "Conjuntos",
    intro: "Todos los conjuntos de la plataforma y su primer administrador.",
    when: "Necesita un servicio que liste todos los conjuntos, que aún no existe.",
    cards: [
      {
        kind: "table",
        title: "Conjuntos registrados",
        span: "full",
        caption: "Conjuntos de la plataforma",
        columns: [
          { label: "Conjunto" },
          { label: "Ciudad" },
          { label: "Unidades", numeric: true },
          { label: "Administración" },
        ],
        rows: [
          ["Altos de Ejemplo", "Bogotá", "248", { tone: "ok", text: "Activa" }],
          ["Reserva del Río", "Medellín", "120", { tone: "ok", text: "Activa" }],
          ["Portal de los Cerros", "Cali", "86", { tone: "warn", text: "Invitación pendiente" }],
          ["Mirador del Lago", "Chía", "0", { tone: "info", text: "Sin administrador" }],
        ],
      },
    ],
  },
  crear: {
    title: "Crear conjunto",
    intro:
      "Registra un conjunto y asigna a su primer administrador, que recibe una invitación por correo.",
    when: "El servicio ya existe en el sistema; esta pantalla se conecta en la fase 1 del panel (pantalla 1.0).",
    cards: [
      {
        kind: "form",
        title: "Datos del conjunto",
        span: "wide",
        fields: [
          { label: "Nombre", value: "Conjunto Altos de Ejemplo" },
          { label: "NIT", value: "900123456-8" },
          { label: "Ciudad", value: "Bogotá" },
          { label: "Dirección", value: "Calle 123 # 45-67" },
        ],
        submit: "Crear conjunto",
      },
      {
        kind: "form",
        title: "Primer administrador",
        span: "narrow",
        fields: [
          { label: "Nombre completo", value: "Laura Pérez" },
          { label: "Correo", value: "laura.perez@correo.com" },
        ],
        submit: "Enviar invitación",
      },
    ],
  },
} as const satisfies Record<string, PreviewScreenData>;

export type PlatformPreviewSlug = keyof typeof PLATFORM_PREVIEWS;

/** The example cards of a community's summary, beside the real ones. */
export const SUMMARY_CARDS = {
  todo: {
    kind: "todo",
    title: "Por resolver",
    span: "wide",
    items: [
      {
        count: 5,
        title: "Reservas por aprobar",
        sub: "La más antigua lleva 2 días.",
        pill: { tone: "warn", text: "Dos piden el mismo horario" },
        action: "Revisar",
      },
      {
        count: 12,
        title: "Solicitudes abiertas",
        sub: "Daños, ruido y mantenimiento.",
        pill: { tone: "warn", text: "3 sin responsable" },
        action: "Asignar",
      },
      {
        count: 9,
        title: "Paquetes sin entregar",
        sub: "Esperan en portería.",
        pill: { tone: "info", text: "Residentes ya avisados" },
        action: "Ver lista",
      },
      {
        count: 14,
        title: "Invitaciones sin activar",
        sub: "Aún no crean su contraseña.",
        pill: { tone: "bad", text: "4 vencen hoy" },
        action: "Reenviar",
      },
    ],
  },
  account: {
    kind: "stat",
    title: "Estado de cuenta",
    span: "narrow",
    figure: "201",
    unit: "de 248 al día",
    sub: "Actualizado por la administración hoy a las 6:00 p. m.",
    split: { good: 201, owed: 47 },
    keys: ["201 al día", "47 con pendientes"],
  },
  events: {
    kind: "events",
    title: "Próximos eventos",
    span: "wide",
    items: [
      {
        day: "12",
        month: "dic",
        title: "3 reservas del sábado",
        sub: "Salón social 2:00 a 6:00 p. m. y zona BBQ 6:30 p. m.",
      },
      {
        day: "14",
        month: "dic",
        title: "Corte del sorteo de parqueaderos",
        sub: "Lunes, 11:59 p. m.",
        pill: { tone: "info", text: "62 unidades inscritas" },
      },
      {
        day: "19",
        month: "dic",
        title: "Asamblea ordinaria",
        sub: "Sábado, 9:00 a. m. 131 unidades confirmaron.",
      },
    ],
  },
  gate: {
    kind: "feed",
    title: "En la portería",
    span: "narrow",
    items: [
      {
        time: "6:42 p. m.",
        text: "Visitante autorizado",
        pill: { tone: "ok", text: "Entró" },
        sub: "Torre 3 apto 1201",
      },
      { time: "6:15 p. m.", text: "Paquete recibido", sub: "Torre 1 apto 302" },
      {
        time: "5:58 p. m.",
        text: "Código QR repetido",
        pill: { tone: "bad", text: "Rechazado" },
        sub: "Torre 4 apto 801",
      },
    ],
  },
  today: {
    kind: "today",
    title: "Para ti hoy",
    span: "full",
    items: [
      { title: "1 paquete te espera en portería", sub: "Llegó a las 6:15 p. m." },
      {
        title: "María Torres llega hoy",
        sub: "Pase de un solo ingreso, vence a las 11:59 p. m.",
        action: "Ver QR",
      },
      {
        title: "Confirma tu asistencia a la asamblea",
        sub: "Sábado 19 de diciembre, 9:00 a. m.",
        action: "Confirmar",
      },
    ],
  },
  guests: {
    kind: "rows",
    title: "Invitados activos",
    span: "two-thirds",
    rows: [
      {
        title: "María Torres",
        sub: "Un solo ingreso, vence hoy 11:59 p. m.",
        pill: { tone: "ok", text: "Vigente" },
      },
      {
        title: "Juan Ramírez, plomería",
        sub: "Pase de 2 días, vence el 13 de diciembre",
        pill: { tone: "ok", text: "Vigente" },
      },
    ],
  },
  myAccount: {
    kind: "stat",
    title: "Estado de cuenta",
    span: "third",
    figure: "Al día",
    sub: "Tu unidad no tiene pendientes.",
  },
} as const satisfies Record<string, PreviewCard>;

/** The example cards of the platform's start. */
export const PLATFORM_SUMMARY_CARDS = {
  communities: {
    kind: "stat",
    title: "Conjuntos en la plataforma",
    span: "third",
    figure: "4",
    unit: "conjuntos",
    sub: "454 unidades en total",
  },
  admins: {
    kind: "stat",
    title: "Administradores activos",
    span: "third",
    figure: "3",
    unit: "de 4",
    sub: "Un conjunto espera a su primer administrador",
    meter: "75%",
  },
  invitations: {
    kind: "stat",
    title: "Invitaciones pendientes",
    span: "third",
    figure: "1",
    unit: "invitación",
    sub: "Vence en 2 días",
  },
  recent: {
    kind: "rows",
    title: "Últimos conjuntos creados",
    span: "full",
    rows: [
      {
        title: "Mirador del Lago",
        sub: "Chía. Creado hoy",
        pill: { tone: "info", text: "Sin administrador" },
        action: "Asignar administrador",
      },
      {
        title: "Portal de los Cerros",
        sub: "Cali. Creado el 2 de diciembre",
        pill: { tone: "warn", text: "Invitación pendiente" },
        action: "Reenviar invitación",
      },
      {
        title: "Reserva del Río",
        sub: "Medellín. Creado el 18 de noviembre",
        pill: { tone: "ok", text: "Activo" },
      },
    ],
  },
} as const satisfies Record<string, PreviewCard>;
