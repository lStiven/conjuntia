import type { Permission } from "../../api/generated/model";

export type Action = "load" | "create" | "edit" | "assign" | "end" | "staff" | "history";

type ByAction = Record<Action, string>;

/** The six permissions in the words of the approved mockup. */
export const PERMISSION_LABELS: Record<Permission, string> = {
  "community.configure": "Configurar el conjunto",
  "units.manage": "Gestionar unidades y personas",
  "events.convene": "Convocar asambleas",
  "reservations.approve": "Aprobar reservas",
  "service_requests.handle": "Atender solicitudes",
  "gatehouse.operate": "Operar la portería",
};

export const PERMISSION_ORDER: readonly Permission[] = [
  "community.configure",
  "units.manage",
  "events.convene",
  "reservations.approve",
  "service_requests.handle",
  "gatehouse.operate",
];

/** The permissions in one or two words, for a table row (the long labels are for the forms). */
export const PERMISSION_SHORT: Record<Permission, string> = {
  "community.configure": "Configurar",
  "units.manage": "Unidades y personas",
  "events.convene": "Asambleas",
  "reservations.approve": "Reservas",
  "service_requests.handle": "Solicitudes",
  "gatehouse.operate": "Portería",
};

/** Every text of the roles screen (screen 1.3, redesigned as design roadmap 2.5), for review. */
export const texts = {
  title: "Roles y permisos",
  intro: "Quién puede hacer qué en el conjunto.",
  signIn: "Ingresar",
  retry: "Reintentar",
  loading: "Cargando los roles…",
  loadFailed: "No pudimos cargar los roles. Inténtalo de nuevo.",
  forbidden: "No tienes permiso para ver los roles de este conjunto.",
  notFound: "No encontramos este conjunto. Puede que ya no pertenezcas a él.",
  assignRole: "Asignar rol",
  close: "Cerrar",
  cancel: "Cancelar",
  tabs: { label: "Qué ver", people: "Personas", roles: "Roles" },
  people: {
    caption: "Asignaciones de roles",
    person: "Persona",
    role: "Rol",
    validity: "Vigencia",
    actions: "Acciones",
    since: (date: string) => `Desde ${date}`,
    until: (date: string) => `Hasta ${date}`,
    by: (who: string) => `Asignado por ${who}`,
    byPlatform: "Asignado por la plataforma",
    end: "Terminar",
    endLabel: (who: string) => `Terminar el rol de ${who}`,
    confirm: (role: string, who: string) =>
      `¿Terminar el rol «${role}» de ${who}? Queda cerrado en el historial y pierde esos permisos ahora mismo.`,
    confirmEnd: "Sí, terminar",
    ended: (who: string) => `El rol de ${who} terminó.`,
    empty: "Nadie tiene un rol todavía",
    emptyHint: "Asigna el primero con «Asignar rol».",
  },
  roles: {
    intro:
      "Un rol agrupa permisos. Si cambias uno, vale desde ya para todas las personas que lo tienen.",
    create: "Crear rol",
    caption: "Roles y sus permisos",
    role: "Rol",
    permissions: "Permisos",
    people: "Personas",
    actions: "Acciones",
    system: "Del sistema",
    all: "Todos los permisos",
    nobody: "ninguno",
    holders: (n: number) =>
      n === 0 ? "Nadie todavía" : n === 1 ? "1 persona" : `${String(n)} personas`,
    view: "Ver",
    edit: "Editar",
    viewLabel: (name: string) => `Ver el rol ${name}`,
    editLabel: (name: string) => `Editar el rol ${name}`,
    saved: "Los permisos quedaron guardados.",
    created: (name: string) => `Creaste el rol «${name}».`,
    platform: "La plataforma",
    someone: "Alguien de la administración",
  },
  panel: {
    assignTitle: "Asignar un rol",
    staffTitle: "Registrar personal",
    createTitle: "Crear un rol",
    submitting: "Guardando…",
  },
  assign: {
    role: "¿Qué rol?",
    until: "¿Hasta cuándo? (opcional)",
    untilHelp: "Sin fecha, el rol no termina solo.",
    notListed: "¿No está en la lista? Registrar personal",
    submit: "Asignar rol",
    submitting: "Asignando…",
    done: (who: string, role: string) => `${who} ahora tiene el rol «${role}».`,
    missing: "Elige una persona y un rol.",
  },
  create: {
    name: "Nombre del rol",
    nameHelp: "No se puede cambiar después.",
    permissions: "Permisos",
    submit: "Crear rol",
    submitting: "Creando…",
    missing: "Escribe el nombre y elige al menos un permiso.",
  },
  edit: {
    help: "Los cambios valen desde ya para todas las personas que tienen este rol.",
    systemNote: "Es un rol del sistema: sus permisos no se editan.",
    save: "Guardar permisos",
    saving: "Guardando…",
    noPermission: "Elige al menos un permiso.",
    history: "Historial de cambios",
    historyEmpty: "Este rol nunca se ha editado.",
    historyLoading: "Cargando el historial…",
    historyFailed: "No pudimos cargar el historial.",
    changed: (who: string, before: string, after: string) =>
      `${who} cambió los permisos de «${before}» a «${after}».`,
  },
  staff: {
    intro:
      "Para quien trabaja en el conjunto sin vivir en él (un portero, aseo). Si su correo ya tiene cuenta queda vinculado; si no, recibe una invitación. Cuando tenga cuenta se le asigna un rol.",
    fullName: "Nombre completo",
    documentType: "Tipo de documento",
    documentNumber: "Número de documento",
    email: "Correo electrónico",
    submit: "Registrar",
    submitting: "Registrando…",
    done: (name: string) =>
      `Registraste a ${name}. Podrás asignarle un rol cuando tenga cuenta: si aún no la tiene, le llega una invitación al correo.`,
    missing: "Completa todos los datos.",
  },
  documentTypes: {
    CC: "Cédula de ciudadanía",
    CE: "Cédula de extranjería",
    TI: "Tarjeta de identidad",
    PA: "Pasaporte",
    PPT: "Permiso por protección temporal",
  },
  problems: {
    offline: "No pudimos comunicarnos con el servidor. Revisa tu conexión e inténtalo de nuevo.",
    unknown: "Algo salió mal. Inténtalo de nuevo en unos minutos.",
    sessionEnded: "Tu sesión terminó. Ingresa de nuevo para continuar.",
    tooMany: "Hiciste demasiados intentos seguidos. Espera un momento e inténtalo de nuevo.",
    forbidden: {
      load: "No tienes permiso para ver esto.",
      create: "No puedes crear un rol con permisos que tú no tienes.",
      edit: "No puedes editar este rol: necesitas tener todos los permisos que tiene y los que le vas a dar.",
      assign:
        "No puedes asignar este rol: necesitas tener sus permisos, y solo un administrador asigna el rol de administrador.",
      end: "No puedes terminar este rol: necesitas tener sus permisos.",
      staff: "No tienes permiso para registrar personal.",
      history: "No tienes permiso para ver este historial.",
    } satisfies ByAction,
    notFound: {
      load: "No encontramos el conjunto.",
      create: "No encontramos el conjunto.",
      edit: "Ese rol ya no existe.",
      assign: "No encontramos a la persona o el rol. Puede que ya no existan.",
      end: "Esa asignación ya no existe: puede que otra persona la terminó.",
      staff: "No encontramos el conjunto.",
      history: "Ese rol ya no existe.",
    } satisfies ByAction,
    conflict: {
      load: "Otro cambio está en curso. Inténtalo de nuevo.",
      create: "Ya existe un rol con ese nombre.",
      edit: "Otro cambio sobre este rol está en curso. Inténtalo de nuevo.",
      assign: "Esa persona ya tiene ese rol en esas fechas, o un cambio está en curso.",
      end: "No se puede terminar: el conjunto debe conservar al menos un administrador, o ya terminó.",
      staff: "Ese documento o correo ya está registrado en el conjunto.",
      history: "Otro cambio está en curso. Inténtalo de nuevo.",
    } satisfies ByAction,
    refused: {
      load: "La solicitud no es válida.",
      create: "El nombre o los permisos no son válidos (hasta 60 letras y al menos un permiso).",
      edit: "Los permisos no son válidos, o es un rol del sistema, que no se edita.",
      assign:
        "No se pudo asignar: la persona debe tener cuenta, el rol de administrador no lleva fecha de fin y la fecha no puede ser de antes de hoy.",
      end: "No se puede terminar esta asignación.",
      staff: "Revisa el nombre, el documento y el correo.",
      history: "La solicitud no es válida.",
    } satisfies ByAction,
  },
} as const;
