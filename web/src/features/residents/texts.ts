/** Every text of the community picker and the community's start screen, for review. */
export const texts = {
  picker: {
    title: "Tus conjuntos",
    greeting: (firstName: string) => `Hola, ${firstName}`,
    loading: "Cargando tus conjuntos…",
    loadFailed: "No pudimos cargar tus conjuntos. Inténtalo de nuevo.",
    retry: "Reintentar",
    sessionEnded: "Tu sesión terminó. Ingresa de nuevo para continuar.",
    signIn: "Ingresar",
    empty:
      "Todavía no perteneces a ningún conjunto. Cuando la administración te registre, aparecerá aquí.",
    emptyPlatform: "Administras la plataforma. Aún no hay conjuntos a los que puedas entrar.",
    platformAdministrator: "Administras la plataforma",
    platformPanel: "Ir al panel de la plataforma",
    platformPanelHint: "Todos los conjuntos de Mi Conjunto y el alta de conjuntos nuevos.",
    yours: "Tus conjuntos",
    yoursHint: "Los conjuntos a los que perteneces. Entra para administrarlos o ver tu unidad.",
    enter: (name: string) => `Entrar a ${name}`,
    /** The community entered last on this device (design roadmap 2.2). */
    enterLast: "Entrar al último conjunto",
    enterLastHint: (name: string) => `${name}, el último en el que entraste en este dispositivo.`,
  },
  shell: {
    changeCommunity: "Cambiar de conjunto",
    backToPlatform: "Volver al panel de la plataforma",
    mainNav: "Secciones del conjunto",
    loading: "Cargando tu conjunto…",
    notFound: "No encontramos este conjunto. Puede que ya no pertenezcas a él.",
    loadFailed: "No pudimos cargar tu conjunto. Inténtalo de nuevo.",
    retry: "Reintentar",
    sessionEnded: "Tu sesión terminó. Ingresa de nuevo para continuar.",
    signIn: "Ingresar",
    backToPicker: "Volver a tus conjuntos",
    skip: "Saltar al contenido",
    legend:
      "Las secciones atenuadas aún no están conectadas: muestran una vista previa con datos de ejemplo.",
    /** A platform administrator once the community has its own administration (2026-12-15). */
    readOnly:
      "Solo lectura: este conjunto ya tiene administración. Para cambiar algo aquí, pide a la administración del conjunto que te asigne un rol.",
  },
  /** The role line of the header: how the person enters this community (design roadmap 2.7). */
  role: {
    platform: "Administración de la plataforma",
    administration: "Administración del conjunto",
    staff: "Personal del conjunto",
    owner: "Propietario o propietaria",
    tenant: "Arrendatario o arrendataria",
    household: "Núcleo familiar",
    unit: (tower: string, number: string) => `Torre ${tower}, apartamento ${number}`,
  },
  home: {
    nothingYet:
      "Las pantallas de tu conjunto se van abriendo por etapas. Aquí aparecerán las que te corresponden.",
    /** "jueves, 11 de diciembre", in Bogotá. */
    today: (now: Date) =>
      new Intl.DateTimeFormat("es-CO", {
        weekday: "long",
        day: "numeric",
        month: "long",
        timeZone: "America/Bogota",
      }).format(now),
    /** The short "who sees what" of design roadmap 2.7; the full table is in web/CLAUDE.md. */
    whoSees: {
      title: "¿Qué ve cada papel?",
      rows: [
        "Administración del conjunto: unidades, residentes, estado de cuenta, roles, reglas y avisos.",
        "Personal: solo las secciones de sus permisos, como Portería, Reservas o Solicitudes.",
        "Propietarios, arrendatarios y núcleo familiar: lo de su unidad (Mi unidad, Paquetes y Bandeja); propietarios y arrendatarios también su estado de cuenta y sus visitantes, y los propietarios sus asambleas.",
        "Administración de la plataforma: todo, para ayudar a crear el conjunto. Cuando el conjunto ya tiene administración, solo puede leer.",
      ],
    },
    staffLead: "Lo que pide tu atención en el conjunto.",
    residentLead: "Lo de tu unidad, de un vistazo.",
  },
  preview: {
    notFound: "No encontramos esta página.",
    back: "Volver al inicio",
  },
  nav: {
    label: "Secciones del conjunto",
    home: "Inicio",
    soon: "Próximo",
    /** The closed group of the sections that are not connected yet (design roadmap 1.4). */
    coming: "Próximamente",
    comingNote: "Abren una vista previa con datos de ejemplo.",
    /** The phone menu's "Más" (design roadmap 2.1). */
    more: {
      more: "Más",
      moreHere: "la pantalla abierta está aquí",
      moreSections: "Más secciones",
      close: "Cerrar el menú",
    },
    groups: {
      conjunto: "Conjunto",
      operacion: "Operación",
      decisiones: "Decisiones",
      comunicacion: "Comunicación",
      unidad: "Mi unidad",
    },
  },
  sections: {
    units: {
      label: "Unidades",
      hint: "Unidades y coeficientes del conjunto",
    },
    people: { label: "Residentes", hint: "Propietarios, arrendatarios y núcleo familiar" },
    lottery: { label: "Sorteo de parqueaderos", hint: "Inscripción, sorteo y lista de espera" },
    notices: { label: "Avisos", hint: "Comunicados para los residentes" },
    inbox: { label: "Bandeja", hint: "Avisos de la administración" },
    roles: { label: "Roles", hint: "Roles, permisos y quién los tiene" },
    rules: { label: "Reglas", hint: "Valores del conjunto y su historial" },
    account: { label: "Estado de cuenta", hint: "Pendientes de cada unidad" },
    gate: { label: "Portería", hint: "Entradas y salidas del conjunto" },
    gatePackages: { label: "Paquetes", hint: "Recibir y entregar en la portería" },
    gateLog: { label: "Minuta", hint: "Lo que pasó por cada portería" },
    reservations: { label: "Reservas", hint: "Zonas comunes y solicitudes de reserva" },
    requests: { label: "Solicitudes", hint: "Daños y solicitudes de los residentes" },
    assemblies: { label: "Asambleas", hint: "Convocatorias, asistencia y votaciones" },
    myUnit: { label: "Mi unidad", hint: "Estado de cuenta y quiénes viven en ella" },
    visitors: { label: "Visitantes", hint: "Códigos de un día y pases temporales" },
    packages: { label: "Paquetes", hint: "Paquetes y movimientos en la portería" },
  },
} as const;
