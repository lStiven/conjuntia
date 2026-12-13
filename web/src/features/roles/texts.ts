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

const count = (n: number, one: string, many: string) =>
  `${n.toLocaleString("es-CO")} ${n === 1 ? one : many}`;

/** Every text of the roles screen (screen 1.3), for review. */
export const texts = {
  title: "Roles y permisos",
  intro:
    "Quién puede hacer qué en el conjunto. Un rol se asigna a una persona, con fecha de inicio y, si quieres, de fin.",
  back: "Inicio del conjunto",
  signIn: "Ingresar",
  retry: "Reintentar",
  loading: "Cargando los roles…",
  loadFailed: "No pudimos cargar los roles. Inténtalo de nuevo.",
  forbidden: "No tienes permiso para ver los roles de este conjunto.",
  notFound: "No encontramos este conjunto. Puede que ya no pertenezcas a él.",
  roles: {
    title: "Roles del conjunto",
    count: (n: number) => count(n, "rol", "roles"),
    caption: "Roles y sus permisos",
    role: "Rol",
    permissions: "Permisos",
    kind: "Tipo",
    system: "Del sistema",
    custom: "Creado en el conjunto",
    edit: "Editar permisos",
    history: "Historial",
    hideHistory: "Ocultar historial",
    save: "Guardar permisos",
    saving: "Guardando…",
    cancel: "Cancelar",
    editHelp: "Los cambios valen desde ya para todas las personas que tienen este rol.",
    saved: "Los permisos quedaron guardados.",
    noPermission: "Elige al menos un permiso.",
    historyEmpty: "Este rol nunca se ha editado.",
    historyLoading: "Cargando el historial…",
    historyFailed: "No pudimos cargar el historial.",
    changed: (who: string, before: string, after: string) =>
      `${who} cambió los permisos de «${before}» a «${after}».`,
    nobody: "ninguno",
    platform: "La plataforma",
    someone: "Alguien de la administración",
    systemNote: "Los roles del sistema no se editan.",
  },
  create: {
    title: "Crear un rol",
    name: "Nombre del rol",
    nameHelp: "No se puede cambiar después.",
    permissions: "Permisos",
    submit: "Crear rol",
    submitting: "Creando…",
    created: (name: string) => `Creaste el rol «${name}».`,
    missing: "Escribe el nombre y elige al menos un permiso.",
  },
  assignments: {
    title: "Personas con rol",
    count: (n: number) => count(n, "vigente", "vigentes"),
    caption: "Asignaciones de roles",
    person: "Persona",
    role: "Rol",
    since: "Desde",
    until: "Hasta",
    by: "Asignado por",
    actions: "Acciones",
    noEnd: "Sin fecha de fin",
    platform: "Plataforma",
    unknown: "Administración del conjunto",
    end: "Terminar",
    confirmEnd: "Sí, terminar",
    cancel: "Cancelar",
    ended: "La asignación terminó.",
    empty: "Nadie tiene un rol todavía.",
    note: "Terminar un rol no borra nada: la asignación queda cerrada y se conserva en el historial. El conjunto siempre debe tener al menos un administrador.",
  },
  assign: {
    title: "Asignar un rol",
    person: "Persona",
    role: "Rol",
    roleChoose: "Elige un rol",
    until: "Hasta (opcional)",
    untilHelp: "Sin fecha, el rol no termina solo.",
    submit: "Asignar rol",
    submitting: "Asignando…",
    done: (who: string, role: string) => `${who} ahora tiene el rol «${role}».`,
    missing: "Elige una persona y un rol.",
  },
  staff: {
    title: "Registrar personal",
    intro:
      "Para quien trabaja en el conjunto sin vivir en él (un portero, aseo). Si su correo ya tiene cuenta queda vinculado; si no, recibe una invitación. Después se le asigna un rol.",
    fullName: "Nombre completo",
    documentType: "Tipo de documento",
    documentNumber: "Número de documento",
    email: "Correo electrónico",
    submit: "Registrar",
    submitting: "Registrando…",
    done: (name: string) => `${name} quedó registrada. Ahora asígnale un rol.`,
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
