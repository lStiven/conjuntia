import { unitName } from "../communities";

const list = new Intl.ListFormat("es-CO");
const items = (n: number) => `${n.toLocaleString("es-CO")} ${n === 1 ? "pendiente" : "pendientes"}`;
const units = (n: number) => `${n.toLocaleString("es-CO")} ${n === 1 ? "unidad" : "unidades"}`;
const KIND_WORDS = "Escribe administration_fee, fine u other.";

/** Every text of the account status screen (1.4), for review. */
export const texts = {
  /** The short names of the screen's cards on a phone, over the row that slides. */
  tabs: { search: "Buscar", files: "Archivo" },
  title: "Estado de cuenta",
  intro: "Aquí solo se registra si una unidad tiene pendientes. No hay valores, pagos ni saldos.",
  loading: "Cargando las unidades…",
  loadFailed: "No pudimos cargar las unidades. Inténtalo de nuevo.",
  retry: "Reintentar",
  sessionEnded: "Tu sesión terminó. Ingresa de nuevo para continuar.",
  signIn: "Ingresar",
  forbidden: "No tienes permiso para ver el estado de cuenta de este conjunto.",
  notFound: "No encontramos este conjunto. Puede que ya no pertenezcas a él.",
  kinds: {
    administration_fee: "Cuota de administración",
    fine: "Multa",
    other: "Otro",
  },
  kindOptions: {
    administration_fee: "Cuota",
    fine: "Multa",
    other: "Otro",
  },
  search: {
    title: "Buscar una unidad",
    noUnits: "El conjunto todavía no tiene unidades. Cárgalas desde la sección Unidades.",
  },
  unit: {
    title: unitName,
    loading: "Cargando los pendientes de la unidad…",
    failed: "No pudimos cargar los pendientes de la unidad.",
    notFound: "No encontramos esta unidad. Puede que ya no exista en el conjunto.",
    goodStanding: "Al día",
    owing: "Con pendientes",
    caption: "Pendientes de la unidad",
    empty: "Esta unidad no tiene pendientes registrados.",
    pending: "Pendiente",
    incurred: "Causado",
    incurredOn: (date: string) => `Causado el ${date}`,
    state: "Estado",
    actions: "Acciones",
    open: "Abierto",
    closedOn: (date: string) => `Cerrado el ${date}`,
    close: "Cerrar",
    closeLabel: (reason: string) => `Cerrar pendiente: ${reason}`,
    closing: "Cerrando…",
    closed: "Pendiente cerrado.",
    detail: "Detalle",
    detailLabel: (reason: string) => `Detalle del pendiente: ${reason}`,
    note: "Una unidad está al día solo cuando no tiene ningún pendiente abierto. Los cerrados quedan en el historial.",
  },
  detail: {
    unit: "Unidad",
    reason: "Motivo",
    incurred: "Fecha en que se causó",
    state: "Estado",
    opened: "Registrado",
    closed: "Cerrado",
    by: (who: string) => `Por ${who}`,
    platform: "la administración de la plataforma",
    someone: "alguien de la administración",
    back: "Volver",
    close: "Cerrar el detalle",
  },
  register: {
    title: "Registrar un pendiente",
    kind: "Tipo",
    reason: "Motivo",
    reasonHint: "Hasta 200 caracteres. No escribas datos personales.",
    date: "Fecha en que se causó",
    dateHint: "No puede ser posterior a hoy. Si la dejas vacía, es hoy.",
    submit: "Registrar pendiente",
    submitting: "Registrando…",
    noReason: "Escribe el motivo del pendiente.",
    done: "Pendiente registrado.",
  },
  /** What a file with many items says and does (mockup "MC · 15"). */
  files: {
    title: "Varios pendientes con un archivo",
    template: "Descargar plantilla",
    /** What the rows of the templates say. No tower has this name, so they record nothing. */
    example: { tower: "Ejemplo", reason: "Escribe aquí el motivo" },
    open: {
      label: "Registrar",
      help: "Cada fila registra un pendiente en una unidad.",
      templateFile: "plantilla-registrar-pendientes.csv",
      columns: {
        kind: {
          name: "Tipo",
          what: "Cuota de administración, multa u otro. La plantilla trae cómo se escribe cada uno.",
        },
        reason: { name: "Motivo", what: "Hasta 200 letras, sin datos personales." },
        date: { name: "Fecha", what: "Año-mes-día: 2026-12-05. Vacía es hoy." },
      },
      found: (n: number) => `${items(n)} para registrar`,
      action: (n: number) => `Registrar ${items(n)}`,
      nothing: "No se registró nada.",
      done: (n: number) => `${items(n)} ${n === 1 ? "registrado" : "registrados"}`,
      doneMore: (n: number) =>
        n === 1
          ? "Ya aparece en el estado de cuenta de su unidad."
          : "Ya aparecen en el estado de cuenta de cada unidad.",
    },
    close: {
      label: "Cerrar",
      help: "Cada fila cierra los pendientes de una unidad.",
      templateFile: "plantilla-cerrar-pendientes.csv",
      columns: {
        kind: {
          name: "Tipo",
          what: "Cierra solo los de ese tipo. Vacío cierra todos los de la unidad.",
        },
      },
      all: "Todos",
      found: (n: number) => `${units(n)} para cerrar pendientes`,
      everything: (n: number) =>
        `En ${units(n)} se cierran todos los pendientes, porque la fila no dice el tipo.`,
      final: "Un pendiente cerrado no se vuelve a abrir.",
      action: (n: number) => `Cerrar pendientes de ${units(n)}`,
      nothing: "No se cerró nada.",
      done: (n: number) => `${items(n)} ${n === 1 ? "cerrado" : "cerrados"}`,
      doneNone: "No se cerró ningún pendiente",
      doneMore: "Quedan en el historial de cada unidad.",
      line: (line: number) => `fila ${line.toLocaleString("es-CO")}`,
      /** The first names and how many more: a long file never makes an endless sentence. */
      skipped: (names: readonly string[]) => {
        const shown = names.slice(0, 5);
        const rest = names.length - shown.length;
        const all = rest > 0 ? [...shown, `${rest.toLocaleString("es-CO")} más`] : shown;
        return `No tenían pendientes abiertos de ese tipo: ${list.format(all)}.`;
      },
    },
    /** What is wrong with a row, after "Fila 7:". */
    errors: {
      noKind: `falta el tipo. ${KIND_WORDS}`,
      kind: (written: string) => `el tipo «${written}» no existe. ${KIND_WORDS}`,
      noReason: "falta el motivo.",
      longReason: "el motivo tiene más de 200 letras.",
      date: (written: string) => `la fecha «${written}» no se entiende. Escríbela así: 2026-12-05.`,
      noDay: (date: string) => `la fecha ${date} no existe.`,
      future: (date: string) => `la fecha ${date} es posterior a hoy.`,
    },
  },
  problems: {
    offline: "No pudimos conectar con el servidor. Revisa tu conexión e inténtalo de nuevo.",
    sessionEnded: "Tu sesión terminó. Ingresa de nuevo para continuar.",
    forbidden: "No tienes permiso para cambiar el estado de cuenta de este conjunto.",
    notFound: "No encontramos la unidad o el pendiente. Puede que ya no exista.",
    tooLarge: "El archivo es demasiado grande. Divídelo en partes más pequeñas.",
    notCsv: "El archivo no es un CSV de texto en UTF-8. Expórtalo de nuevo como CSV.",
    tooSlow: "El envío tardó demasiado y se canceló. Inténtalo de nuevo.",
    unexpected: "No pudimos completar la acción. Inténtalo de nuevo.",
    invalidFile:
      "El archivo no se pudo leer. Revisa que sea un CSV con las columnas de la plantilla.",
    rejected: "El archivo tiene filas con errores. No se cambió nada.",
    fileConflict:
      "Otra carga está en curso o este archivo ya se envió con otro contenido. Espera unos segundos e inténtalo de nuevo.",
    alreadyClosed: "Ese pendiente ya estaba cerrado. Mostramos la lista al día.",
    invalidItem:
      "Revisa el motivo y la fecha: el motivo lleva hasta 200 caracteres y la fecha no puede ser posterior a hoy.",
  },
} as const;
