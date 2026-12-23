import type { PreviewCard, PreviewScreenData } from "./types";

/*
 * Example data for the sections that are not connected yet, drawn from the sketch
 * "MC · 1 Boceto · Panel interno". Every name, number and date is fictional. It is never sent to the backend, never
 * mixed with real data and always shown under the preview banner or an "Ejemplo" tag (decided
 * 2026-12-11 at the author's request, see web/CLAUDE.md). It shows nothing the module
 * CLAUDE.md files do not allow the person who sees it.
 */

/** The backend is built, the screen has no date yet (the web roadmap lists only phase 1). */
const LATER = "El servicio ya existe en el sistema; esta pantalla aún no tiene fecha.";

export const COMMUNITY_PREVIEWS = {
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

/** The example cards of a community's summary, beside the real ones. */
export const SUMMARY_CARDS = {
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
      {
        title: "Una caja te espera en portería",
        sub: "Llegó hoy a las 6:15 p. m.",
        action: "Ver paquete",
      },
      {
        title: "Un sobre te espera en portería",
        sub: "Llegó ayer a las 10:40 a. m.",
        action: "Ver paquete",
      },
    ],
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
