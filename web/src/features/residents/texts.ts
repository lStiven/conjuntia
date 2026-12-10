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
  },
  home: {
    platformAdministrator: "Administras la plataforma",
    comingSoon: "Próximo",
    nothingYet:
      "Las pantallas de tu conjunto se van abriendo por etapas. Aquí aparecerán las que te corresponden.",
  },
  sections: {
    units: {
      label: "Unidades y personas",
      hint: "Unidades, coeficientes, propietarios e inquilinos",
    },
    rules: { label: "Reglas y roles", hint: "Reglas del conjunto, roles y asignaciones" },
    account: { label: "Estado de cuenta", hint: "Pendientes de cada unidad" },
    gate: { label: "Portería", hint: "Entradas, salidas y paquetes" },
    assemblies: { label: "Asambleas", hint: "Convocatorias, asistencia y votaciones" },
    myUnit: { label: "Mi unidad", hint: "Visitantes, paquetes y movimientos" },
  },
} as const;
