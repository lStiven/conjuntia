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
  steps: {
    label: "Pasos",
    community: "1. Datos del conjunto",
    administrator: "2. Primer administrador",
    done: "(hecho)",
    current: "(paso actual)",
  },
  create: {
    title: "Crear un conjunto",
    intro:
      "Registra el conjunto residencial. En el siguiente paso asignas a su primer administrador.",
    formTitle: "Datos del conjunto",
    name: "Nombre del conjunto",
    nit: "NIT",
    nitHint:
      "Con su dígito de verificación, por ejemplo 900123456-7. Cada NIT se registra una sola vez.",
    city: "Ciudad",
    address: "Dirección",
    submit: "Crear conjunto y continuar",
    submitting: "Creando el conjunto…",
    cancel: "Cancelar",
    nextTitle: "Qué pasa después",
    nextUnits: "El conjunto queda sin unidades",
    nextUnitsText: "Las cargas desde un archivo CSV al entrar a él.",
    nextAdmin: "Su administrador gestiona todo",
    nextAdminText: "Unidades, personas, roles y reglas.",
    nextNit:
      "Si el NIT ya está registrado, no se crea un segundo conjunto y el sistema te lo dice.",
  },
  administrator: {
    title: "Primer administrador",
    intro:
      "Registra a la persona que administrará el conjunto. Si aún no tiene cuenta, le enviamos una invitación a su correo.",
    loading: "Cargando el conjunto…",
    formTitle: "Datos de la persona",
    fullName: "Nombre completo",
    documentType: "Tipo de documento",
    documentNumber: "Número de documento",
    email: "Correo electrónico",
    emailHint: "La invitación se envía a esta dirección.",
    submit: "Asignar administrador",
    submitting: "Asignando…",
    resend: "Reenviar invitación",
    resendHasAccount:
      "Esa dirección ya tiene una cuenta activa: no hace falta invitarla. Pulsa «Asignar administrador».",
    doneTitle: "Administrador asignado",
    back: "Atrás",
    summaryTitle: "Resumen del conjunto",
    factName: "Nombre",
    factNit: "NIT",
    factCity: "Ciudad",
    factAddress: "Dirección",
    summaryNote:
      "El sistema no repite a una persona: si el documento o el correo ya están en uso, no la asigna y te lo dice.",
    invited: (email: string, expires: string) =>
      `Enviamos la invitación a ${email}. Vence el ${expires}. Cuando la persona active su cuenta, vuelve a esta página y pulsa «Asignar administrador».`,
    invitedNote:
      "Reenviar la invitación reemplaza la anterior: solo sirve el enlace más reciente. Esta página tiene su propia dirección; guárdala para volver.",
    done: (person: string, community: string) => `Listo: ${person} administra ${community}.`,
    enter: "Entrar al conjunto",
    another: "Crear otro conjunto",
    notFound: "No encontramos este conjunto.",
    loadFailed: "No pudimos cargar el conjunto. Inténtalo de nuevo.",
    documentTypes: {
      CC: "Cédula de ciudadanía",
      CE: "Cédula de extranjería",
      TI: "Tarjeta de identidad",
      PA: "Pasaporte",
      PPT: "PPT",
    },
  },
  problems: {
    network: "No pudimos conectar con el servidor. Revisa tu conexión e inténtalo de nuevo.",
    sessionEnded: "Tu sesión terminó. Ingresa de nuevo para continuar.",
    forbidden: "Solo la administración de la plataforma puede hacer esto.",
    failed: "Algo falló al guardar. Inténtalo de nuevo.",
    nitTaken: "Ese NIT ya está registrado: no se crea un segundo conjunto.",
    communityInvalid:
      "Revisa los datos: ningún campo puede quedar vacío y el NIT va con su dígito de verificación, por ejemplo 900123456-7.",
    personInvalid: "Revisa los datos de la persona: el nombre, el documento y el correo.",
    communityGone: "No encontramos este conjunto.",
    assignConflict:
      "No pudimos asignarla. Puede que la persona aún no haya activado su cuenta (o que esté desactivada), que su documento ya esté registrado en este conjunto o que su cuenta ya tenga una persona aquí.",
  },
  sections: {
    communities: { label: "Conjuntos", hint: "Todos los conjuntos de la plataforma" },
    create: {
      label: "Crear conjunto",
      hint: "Registra un conjunto y asigna a su primer administrador",
    },
  },
} as const;
