/** Every text of the platform panel, for review. */
export const texts = {
  nav: {
    label: "Secciones de la plataforma",
    home: "Inicio",
    soon: "Próximo",
    group: "Administración",
  },
  shell: {
    changeCommunity: "Mis conjuntos",
    loading: "Cargando el panel…",
    notFound: "No encontramos esta página.",
    loadFailed: "No pudimos cargar el panel. Inténtalo de nuevo.",
    retry: "Reintentar",
    sessionEnded: "Tu sesión terminó. Ingresa de nuevo para continuar.",
    signIn: "Ingresar",
    backToPicker: "Volver a tus conjuntos",
    brand: "Plataforma",
    skip: "Saltar al contenido",
    legend:
      "Las secciones atenuadas aún no están conectadas: muestran una vista previa con datos de ejemplo.",
  },
  home: {
    title: "Plataforma",
    intro: "Administración general de Mi Conjunto: los conjuntos y sus primeros administradores.",
    back: "Volver al inicio",
  },
  sections: {
    communities: { label: "Conjuntos", hint: "Todos los conjuntos de la plataforma" },
    create: {
      label: "Crear conjunto",
      hint: "Registra un conjunto y asigna a su primer administrador",
    },
  },
} as const;
