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
    enter: (name: string) => `Entrar a ${name}`,
  },
  shell: {
    changeCommunity: "Cambiar de conjunto",
    mainNav: "Secciones del conjunto",
    loading: "Cargando tu conjunto…",
    notFound: "No encontramos este conjunto. Puede que ya no pertenezcas a él.",
    loadFailed: "No pudimos cargar tu conjunto. Inténtalo de nuevo.",
    retry: "Reintentar",
    sessionEnded: "Tu sesión terminó. Ingresa de nuevo para continuar.",
    signIn: "Ingresar",
    backToPicker: "Volver a tus conjuntos",
    skip: "Saltar al contenido",
    legend: "Las secciones atenuadas aún no existen en el sistema.",
  },
  home: {
    platformAdministrator: "Administras la plataforma",
    comingSoon: "Próximo",
    nothingYet:
      "Las pantallas de tu conjunto se van abriendo por etapas. Aquí aparecerán las que te corresponden.",
  },
  nav: {
    label: "Secciones del conjunto",
    home: "Inicio",
    soon: "Próximo",
    groups: {
      conjunto: "Conjunto",
      operacion: "Operación",
      decisiones: "Decisiones",
      unidad: "Mi unidad",
    },
  },
  sections: {
    units: {
      label: "Unidades",
      hint: "Unidades y coeficientes del conjunto",
    },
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
