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
    /** A platform administrator with no person in this community: they enter as the platform. */
    asPlatform: "Entras como administración de la plataforma",
    /** Someone of this community who may configure it. */
    administrator: "Administras este conjunto",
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
    adminLead: "Lo que pide tu atención en el conjunto.",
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
    gate: { label: "Portería", hint: "Entradas, salidas y paquetes" },
    reservations: { label: "Reservas", hint: "Zonas comunes y solicitudes de reserva" },
    requests: { label: "Solicitudes", hint: "Daños y solicitudes de los residentes" },
    assemblies: { label: "Asambleas", hint: "Convocatorias, asistencia y votaciones" },
    myUnit: { label: "Mi unidad", hint: "Visitantes, paquetes y movimientos" },
  },
} as const;
