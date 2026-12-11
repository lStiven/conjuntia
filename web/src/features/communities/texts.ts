/** Every text of the units screens, for review. */
export const texts = {
  units: {
    title: "Unidades",
    back: "Inicio del conjunto",
    intro: "Las unidades del conjunto, con su coeficiente de copropiedad.",
    loading: "Cargando las unidades…",
    loadFailed: "No pudimos cargar las unidades. Inténtalo de nuevo.",
    retry: "Reintentar",
    sessionEnded: "Tu sesión terminó. Ingresa de nuevo para continuar.",
    signIn: "Ingresar",
    forbidden: "No tienes permiso para ver las unidades de este conjunto.",
    notFound: "No encontramos este conjunto. Puede que ya no pertenezcas a él.",
    count: (n: number) => `${n.toLocaleString("es-CO")} ${n === 1 ? "unidad" : "unidades"}`,
    empty: "Todavía no hay unidades. Carga el archivo CSV para crearlas.",
  },
  total: {
    title: "Total cargado",
    of: (count: number) =>
      `${count.toLocaleString("es-CO")} ${count === 1 ? "unidad cargada" : "unidades cargadas"}.`,
    tolerance: (value: string) => `Tolerancia del conjunto: ±${value} %`,
    scaleStart: "0 %",
    scaleEnd: "100 %",
    withinTitle: "Dentro de la tolerancia.",
    within: "El total es válido para abrir una asamblea.",
    outsideTitle: "Fuera de la tolerancia.",
    outside:
      "Aún no se puede abrir una asamblea. Revisa si faltan unidades o si hay coeficientes mal cargados.",
    unreadable: "No pudimos calcular el total: algún coeficiente no tiene el formato esperado.",
    below: (gap: string) => `Faltan ${gap} % para llegar a 100 %.`,
    above: (gap: string) => `Sobran ${gap} % sobre 100 %.`,
  },
  list: {
    title: "Lista de unidades",
    caption: "Unidades del conjunto",
    tower: "Torre",
    number: "Número",
    coefficient: "Coeficiente",
  },
  upload: {
    title: "Cargar unidades desde un CSV",
    help: "Archivo CSV con el encabezado tower,number,coefficient, separado por comas. El coeficiente lleva punto decimal (por ejemplo, 0.412000), no coma. Las unidades que ya existen se omiten y se listan con su motivo.",
    file: "Archivo CSV",
    submit: "Cargar unidades",
    submitting: "Cargando…",
    noFile: "Elige un archivo CSV antes de cargar.",
    done: "Resultado de la carga",
    created: (n: number) =>
      `${n.toLocaleString("es-CO")} ${n === 1 ? "unidad creada" : "unidades creadas"}.`,
    nothingNew: "Todas las filas ya existían: no se creó ninguna unidad.",
    skipped: (n: number) =>
      `${n.toLocaleString("es-CO")} ${n === 1 ? "fila omitida porque la unidad ya existía" : "filas omitidas porque las unidades ya existían"}:`,
    skippedRow: (line: number, tower: string, number: string) =>
      `Línea ${String(line)}: torre ${tower}, número ${number}`,
    newTotal: (total: string) => `Total cargado ahora: ${total} %.`,
  },
  problems: {
    offline: "No pudimos conectar con el servidor. Revisa tu conexión e inténtalo de nuevo.",
    sessionEnded: "Tu sesión terminó. Ingresa de nuevo para continuar.",
    forbidden: "No tienes permiso para cargar unidades en este conjunto.",
    notFound: "No encontramos este conjunto.",
    tooLarge: "El archivo es demasiado grande. Divídelo en partes más pequeñas.",
    notCsv: "El archivo no es un CSV de texto en UTF-8. Expórtalo de nuevo como CSV.",
    tooSlow: "La carga tardó demasiado y se canceló. Inténtalo de nuevo.",
    unexpected: "No pudimos cargar el archivo. Inténtalo de nuevo.",
    invalidFile: "El archivo no se pudo leer. Revisa que sea un CSV con el encabezado indicado.",
    rejected: "No se creó ninguna unidad: el archivo tiene filas con errores.",
    rejectedList: "Corrige estas filas y vuelve a cargar el archivo:",
    truncated: "Hay más errores; se muestran los primeros.",
    row: (line: number) => `Línea ${String(line)}`,
    detail: "detalle técnico",
    tooMuch: (total: string) =>
      `No se creó ninguna unidad: con este archivo el total sería ${total} %, por encima del límite del conjunto.`,
    conflict:
      "Otra carga o actualización de coeficientes está en curso, o el conjunto cambió. Revisa la lista e inténtalo de nuevo en unos segundos.",
  },
} as const;
