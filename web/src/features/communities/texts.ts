import { towerName } from "./unitSearch";

/** Every text of the units screens, for review. */
const list = new Intl.ListFormat("es-CO");
const units = (n: number) => `${n.toLocaleString("es-CO")} ${n === 1 ? "unidad" : "unidades"}`;

/** A tower inside a sentence: "la torre B", but "Bloque 3" as it is. */
const inSentence = (tower: string) => towerName(tower).replace(/^Torre /, "la torre ");

export const texts = {
  units: {
    tabs: { total: "Total", list: "Lista", files: "Archivo" },
    title: "Unidades",
    intro: "Las unidades del conjunto, con su coeficiente de copropiedad.",
    loading: "Cargando las unidades…",
    loadFailed: "No pudimos cargar las unidades. Inténtalo de nuevo.",
    retry: "Reintentar",
    sessionEnded: "Tu sesión terminó. Ingresa de nuevo para continuar.",
    signIn: "Ingresar",
    forbidden: "No tienes permiso para ver las unidades de este conjunto.",
    notFound: "No encontramos este conjunto. Puede que ya no pertenezcas a él.",
    count: units,
    empty: "Todavía no hay unidades. Créalas con un archivo.",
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
  list: { title: "Lista de unidades" },
  finder: {
    label: "Buscar una unidad",
    hintTower: (example: string) => `Torre o número, ej.: ${example}`,
    hintNumber: (example: string) => `Número, ej.: ${example}`,
    erase: "Borrar lo escrito",
    close: "Cerrar",
    units: "Unidades encontradas",
    unit: "Unidad",
    tower: "Torre",
    allTowers: "Todas",
    noTower: "Sin torre",
    count: units,
    range: (from: number, to: number, total: number) =>
      `${from.toLocaleString("es-CO")} a ${to.toLocaleString("es-CO")} de ${total.toLocaleString("es-CO")}`,
    previous: "Página anterior",
    next: "Página siguiente",
    nothing: (typed: string) => `No encontramos «${typed}»`,
    howTheyAre: (towers: readonly string[], numbers: readonly string[]) =>
      `${towers.length > 1 && towers.length <= 10 ? `Las torres de este conjunto son ${list.format(towers)}. ` : ""}Los números se escriben así: ${numbers.join(", ")}.`,
    showAll: "Ver todas las unidades",
    notInTower: (tower: string) => `No está en ${tower}`,
    notWithoutTower: "No está entre las unidades sin torre",
    elsewhere: "Hay coincidencias en otras torres.",
    searchEverywhere: "Buscar en todas las torres",
  },
  /** What a file with many units says and does (mockup "MC · 15"). */
  files: {
    title: "Varias unidades con un archivo",
    loading: "Cargando las unidades…",
    columns: {
      tower: {
        name: "Torre",
        what: "Como aparece en Unidades: B. Vacía si la unidad no tiene torre.",
      },
      number: { name: "Número", what: "El número de la unidad: 504." },
      coefficient: { name: "Coeficiente", what: "Hasta seis decimales: 0,412000." },
    },
    total: (from: string, to: string) => `El total pasa de ${from} % a ${to} %.`,
    newTotal: (total: string) => `El total del conjunto es ${total} %.`,
    create: {
      label: "Crear unidades",
      help: "Cada fila crea una unidad. Las que ya existen se dejan igual.",
      template: "Descargar plantilla",
      templateFile: "plantilla-unidades.csv",
      found: (n: number) =>
        n === 1 ? "1 unidad nueva" : `${n.toLocaleString("es-CO")} unidades nuevas`,
      firstTotal: (total: string) => `El total queda en ${total} %.`,
      already: (n: number) =>
        n === 1
          ? "1 unidad del archivo ya existe y se deja igual."
          : `${n.toLocaleString("es-CO")} unidades del archivo ya existen y se dejan igual.`,
      allExist: "Todas las unidades del archivo ya existen",
      allExistNote: "Se dejan igual. Para cambiar su coeficiente, usa «Cambiar coeficientes».",
      above:
        "El total queda por encima de 100 %. Si pasa la tolerancia del conjunto, no se creará ninguna unidad.",
      /** The usual case when the community already has units: a new tower. */
      lowerFirst:
        "Si vas a agregar una torre, baja primero los coeficientes de las unidades actuales en «Cambiar coeficientes».",
      action: (n: number) => `Crear ${units(n)}`,
      nothing: "No se creó nada.",
      done: (n: number) =>
        n === 1 ? "1 unidad creada" : `${n.toLocaleString("es-CO")} unidades creadas`,
      doneNone: "No se creó ninguna unidad",
      skipped: (n: number) =>
        n === 1
          ? "1 unidad ya existía y se dejó igual."
          : `${n.toLocaleString("es-CO")} unidades ya existían y se dejaron igual.`,
      refused: {
        forbidden: "No tienes permiso para cargar unidades en este conjunto.",
        rejected: "El archivo tiene filas con errores. No se creó nada.",
        tooMuch: (total: string) =>
          `No se creó ninguna unidad: con este archivo el total sería ${total} %, por encima del límite del conjunto.`,
      },
    },
    update: {
      label: "Cambiar coeficientes",
      help: (n: number) =>
        `La plantilla trae ${n === 1 ? "la unidad" : `las ${units(n)}`} con su coeficiente de hoy. Cambia los que necesites y sube el archivo.`,
      template: (n: number) => (n === 1 ? "Descargar la unidad" : `Descargar las ${units(n)}`),
      templateFile: "coeficientes.csv",
      found: (n: number) =>
        n === 1 ? "1 coeficiente cambia" : `${n.toLocaleString("es-CO")} coeficientes cambian`,
      change: (from: string, to: string) => `${from} % → ${to} %`,
      noChange: "Ningún coeficiente cambia",
      noChangeNote: "Las unidades del archivo ya tienen ese coeficiente.",
      below: "El total queda por debajo de 100 % hasta que crees las unidades que faltan.",
      above:
        "El total queda por encima de 100 %. Si pasa la tolerancia del conjunto, no se guardará nada.",
      useCreate: "Para agregarla, usa «Crear unidades».",
      action: (n: number) =>
        `Cambiar ${n === 1 ? "1 coeficiente" : `${n.toLocaleString("es-CO")} coeficientes`}`,
      nothing: "No se cambió nada.",
      done: (n: number) =>
        n === 1 ? "1 coeficiente cambiado" : `${n.toLocaleString("es-CO")} coeficientes cambiados`,
      doneNone: "Ningún coeficiente cambió",
      refused: {
        forbidden: "No tienes permiso para cambiar los coeficientes de este conjunto.",
        rejected: "El archivo tiene filas con errores. No se cambió nada.",
        tooMuch: (total: string) =>
          `No se cambió ningún coeficiente: con este archivo el total sería ${total} %, por encima del límite del conjunto.`,
      },
    },
    /** What is wrong with a row, after "Fila 7:". */
    errors: {
      noNumber: "falta el número.",
      longTower: "la torre tiene más de 50 letras.",
      longNumber: "el número tiene más de 50 letras.",
      noTower: (tower: string) => `${inSentence(tower)} no existe.`,
      noUnit: (tower: string, number: string) =>
        `${inSentence(tower)} no tiene la unidad ${number}.`,
      noTowerlessUnit: (number: string) => `no hay una unidad ${number} sin torre.`,
      repeated: (line: number) => `repite la unidad de la fila ${line.toLocaleString("es-CO")}.`,
      noCoefficient: "falta el coeficiente.",
      comma: (written: string, right: string) =>
        `el coeficiente «${written}» lleva coma. Escríbelo con punto: ${right}.`,
      notNumber: (written: string) => `el coeficiente «${written}» no es un número.`,
      decimals: (written: string) => `el coeficiente «${written}» tiene más de seis decimales.`,
      range: "el coeficiente debe ser mayor que 0 y hasta 100.",
    },
  },
  problems: {
    offline: "No pudimos conectar con el servidor. Revisa tu conexión e inténtalo de nuevo.",
    sessionEnded: "Tu sesión terminó. Ingresa de nuevo para continuar.",
    notFound: "No encontramos este conjunto.",
    tooLarge: "El archivo es demasiado grande. Divídelo en partes más pequeñas.",
    notCsv: "El archivo no es un CSV de texto en UTF-8. Expórtalo de nuevo como CSV.",
    tooSlow: "La carga tardó demasiado y se canceló. Inténtalo de nuevo.",
    unexpected: "No pudimos cargar el archivo. Inténtalo de nuevo.",
    invalidFile:
      "El archivo no se pudo leer. Revisa que sea un CSV con las columnas de la plantilla.",
    conflict:
      "Otra carga o actualización de coeficientes está en curso, o el conjunto cambió. Revisa la lista e inténtalo de nuevo en unos segundos.",
  },
  rules: {
    tabs: { pending: "Cambios", history: "Historial" },
    title: "Reglas del conjunto",
    intro:
      "Valores que el conjunto puede ajustar. Cada cambio queda en el historial, con su fecha y si lo hizo la plataforma o la administración del conjunto.",
    loading: "Cargando las reglas…",
    loadFailed: "No pudimos cargar las reglas. Inténtalo de nuevo.",
    retry: "Reintentar",
    sessionEnded: "Tu sesión terminó. Ingresa de nuevo para continuar.",
    signIn: "Ingresar",
    forbidden: "No tienes permiso para ver las reglas de este conjunto.",
    notFound: "No encontramos este conjunto. Puede que ya no pertenezcas a él.",
    yes: "Sí",
    no: "No",
    groups: {
      assemblies: "Asambleas",
      lottery: "Sorteos",
      residents: "Residentes",
      gate: "Portería",
      coefficients: "Coeficientes",
    },
    frequencies: { quarterly: "Trimestral", semiannual: "Semestral", yearly: "Anual" },
    /** Each rule: its name, what the backend allows (repeated, not enforced here) and its unit. */
    fields: {
      min_notice_days: {
        label: "Días mínimos de aviso",
        hint: "Antes de cada asamblea.",
        unit: "días",
        say: (n: number) => (n === 1 ? "1 día" : `${String(n)} días`),
      },
      max_proxies_per_person: {
        label: "Poderes por persona",
        hint: "Cuántos poderes puede recibir una persona.",
        unit: "poderes",
        say: (n: number) => (n === 1 ? "1 poder" : `${String(n)} poderes`),
      },
      unit_with_outstanding_items_may_vote: {
        label: "Una unidad con pendientes puede votar",
        hint: "Si está en No, la unidad con pendientes abiertos no vota.",
        unit: "",
      },
      outstanding_items_deadline_days: {
        label: "Días para ponerse al día",
        hint: "Antes de la asamblea; 1 es el día anterior.",
        unit: "días",
        say: (n: number) => (n === 1 ? "1 día antes" : `${String(n)} días antes`),
      },
      assembly_entry_limit_minutes: {
        label: "Minutos para registrar asistencia",
        hint: "Desde que abre la asamblea. 0 significa sin límite.",
        unit: "min",
        say: (n: number) => (n === 0 ? "Sin límite" : `${String(n)} min`),
      },
      tenant_may_enter_lottery: {
        label: "Un arrendatario puede participar",
        hint: "Por defecto, No.",
        unit: "",
      },
      lottery_frequency: {
        label: "Frecuencia del sorteo",
        hint: "Cada cuánto se sortea.",
        unit: "",
      },
      max_tenants_per_unit: {
        label: "Arrendatarios por unidad",
        hint: "Al mismo tiempo.",
        unit: "personas",
        say: (n: number) => (n === 1 ? "1 persona" : `${String(n)} personas`),
      },
      max_people_per_tenant: {
        label: "Personas a cargo de un arrendatario",
        hint: "Por cada arrendatario.",
        unit: "personas",
        say: (n: number) => (n === 1 ? "1 persona" : `${String(n)} personas`),
      },
      max_active_visitor_qr_per_unit: {
        label: "Códigos QR de visitante activos por unidad",
        hint: "Códigos que pueden estar vigentes a la vez.",
        unit: "códigos",
        say: (n: number) => (n === 1 ? "1 código" : `${String(n)} códigos`),
      },
      max_active_passes_per_unit: {
        label: "Pases temporales activos por unidad",
        hint: "Pases que pueden estar vigentes a la vez.",
        unit: "pases",
        say: (n: number) => (n === 1 ? "1 pase" : `${String(n)} pases`),
      },
      temporary_pass_days: {
        label: "Duración del pase temporal",
        hint: "Días que dura el pase.",
        unit: "días",
        say: (n: number) => (n === 1 ? "1 día" : `${String(n)} días`),
      },
      coefficient_tolerance: {
        label: "Tolerancia sobre el 100 %",
        hint: "Entre 0 y 1, hasta tres decimales. Cuánto puede pasar de 100 % el total de las unidades.",
        unit: "%",
      },
    },
    edit: "Editar",
    done: "Listo",
    cancel: "Cancelar",
    undo: "Deshacer",
    savedTag: "Guardado",
    before: "Antes:",
    now: "ahora:",
    less: "Restar uno",
    more: "Sumar uno",
    between: (min: number, max: number) => `Debe estar entre ${String(min)} y ${String(max)}.`,
    notWhole: "Escribe un número entero, sin puntos ni comas.",
    notDecimal: "Escribe un número, con coma decimal; por ejemplo 0,050.",
    outOfRange: "El sistema no aceptó este valor.",
    betweenDecimal: "Debe estar entre 0 y 1, con hasta tres decimales.",
    restored: (count: number) =>
      count === 1
        ? "Recuperamos 1 cambio sin guardar de tu última visita."
        : `Recuperamos ${String(count)} cambios sin guardar de tu última visita.`,
    moreChanges: (count: number) => `y ${String(count)} más`,
    fewerChanges: "Mostrar menos",
    showGroup: "Mostrar",
    hideGroup: "Ocultar",
    rulesIn: (count: number) => (count === 1 ? "1 regla" : `${String(count)} reglas`),
    pending: (count: number) =>
      count === 1 ? "1 cambio sin guardar" : `${String(count)} cambios sin guardar`,
    pendingNote: "Solo se envían las reglas que cambiaste.",
    pendingTitle: "Cambios sin guardar",
    review: "Revisar",
    pendingEmpty:
      "Sin cambios. Pulsa Editar en una regla; aquí verás lo que tenía y lo que tendrá antes de guardar.",
    groupChanges: (count: number) => (count === 1 ? "1 cambio" : `${String(count)} cambios`),
    change: (label: string, from: string, to: string) => `${label}: de ${from} a ${to}`,
    empty: "(vacío)",
    discard: "Descartar",
    save: "Guardar cambios",
    saving: "Guardando…",
    saved: (count: number) =>
      count === 1
        ? "Cambios guardados: cambió 1 regla. Ya está en el historial."
        : `Cambios guardados: cambiaron ${String(count)} reglas. Ya están en el historial.`,
    savedNothing: "No había nada distinto que guardar.",
    problems: {
      offline: "No pudimos conectar con el servidor. Revisa tu conexión e inténtalo de nuevo.",
      sessionEnded: "Tu sesión terminó. Ingresa de nuevo para continuar.",
      forbidden: "No tienes permiso para cambiar las reglas de este conjunto.",
      notFound: "No encontramos este conjunto.",
      refused: "No se guardó nada: el sistema no aceptó algún valor. Revisa las reglas marcadas.",
      busy: "No se guardó nada: otra persona está cambiando las reglas o las unidades en este momento. Inténtalo de nuevo en unos segundos.",
      toleranceBelowTotal:
        "No se guardó nada. Si bajaste la tolerancia, el total de las unidades ya la supera: corrige primero los coeficientes. También puede que otra persona esté guardando a la vez; inténtalo de nuevo en unos segundos.",
      unexpected: "No pudimos guardar las reglas. Inténtalo de nuevo.",
    },
    history: {
      title: "Historial de cambios",
      order: "Más recientes primero",
      caption: "Cambios de reglas",
      when: "Fecha",
      rule: "Regla",
      before: "Antes",
      after: "Ahora",
      who: "Quién",
      byPlatform: "Plataforma",
      byCommunity: "Administración del conjunto",
      empty: "Aún no hay cambios: el conjunto usa los valores por defecto.",
      loading: "Cargando el historial…",
      loadFailed: "No pudimos cargar el historial.",
    },
  },
} as const;
