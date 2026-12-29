import type { ItemKind, RelationKind } from "../../api/generated/model";
import type { Action } from "./problem";

const count = (n: number, one: string, many: string) =>
  `${n.toLocaleString("es-CO")} ${n === 1 ? one : many}`;

/** Every text of the resident's screens (stage 2, mockup "MC · 7"), for review. */
export const texts = {
  frame: {
    unit: (tower: string, number: string) =>
      tower === "" ? `Unidad ${number}` : `Torre ${tower}, apto ${number}`,
    pick: "Tus unidades en este conjunto",
    noUnit: "No tienes una unidad vigente en este conjunto.",
    titularsOnly:
      "Los códigos de visitante los manejan los propietarios y arrendatarios de la unidad.",
    retry: "Reintentar",
    signIn: "Ingresar",
    back: "Mi unidad",
  },
  roles: {
    owner: "Propietario o propietaria",
    tenant: "Arrendatario o arrendataria",
    household: "Núcleo familiar",
  } satisfies Record<RelationKind, string>,
  unit: {
    title: "Mi unidad",
    tabs: {
      standing: "Estado",
      packages: "Paquetes",
      guests: "Visitas",
      people: "Personas",
    },
    household:
      "Los códigos de visitante y el estado de cuenta los manejan los propietarios y arrendatarios de la unidad.",
  },
  standing: {
    title: "Estado de cuenta",
    loading: "Cargando el estado de cuenta…",
    good: "Al día",
    owing: "Con pendientes",
    none: "No tienes pendientes abiertos",
    open: (n: number) => count(n, "pendiente abierto", "pendientes abiertos"),
    kinds: {
      administration_fee: "Cuota de administración",
      fine: "Multa",
      other: "Otro",
    } satisfies Record<ItemKind, string>,
    incurred: (day: string) => `Causado el ${day}`,
    noteGood:
      "Aquí no hay valores ni pagos: solo si la unidad tiene pendientes con la administración.",
    noteOwing:
      "Aquí no hay valores ni pagos. Si ya pagaste o ves un error, habla con la administración: cuando cierre el pendiente, sale de esta lista.",
  },
  waiting: {
    title: "En portería",
    loading: "Cargando los paquetes…",
    some: (n: number) =>
      n === 1 ? "1 paquete te espera" : `${n.toLocaleString("es-CO")} paquetes te esperan`,
    last: (moment: string) => `El más reciente llegó ${moment}`,
    none: "Nada por recoger",
    delivered: (moment: string) => `El último paquete se entregó ${moment}`,
    see: "Ver paquetes",
    seeAll: "Ver paquetes y movimientos",
  },
  guests: {
    title: "Visitantes vigentes",
    loading: "Cargando los visitantes…",
    none: "No tienes códigos ni pases vigentes.",
    authorize: "Autorizar un visitante",
  },
  people: {
    title: "Quiénes viven aquí",
    count: (n: number) => count(n, "persona", "personas"),
    loading: "Cargando las personas de tu unidad…",
    you: "(tú)",
    manage: "Administrar personas",
    manageHousehold: "Administrar tu hogar",
    kind: { owner: "Propietario", tenant: "Arrendatario", household: "Hogar" } satisfies Record<
      RelationKind,
      string
    >,
    since: (role: string, day: string) => `${role} desde el ${day}`,
    from: (role: string, day: string) => `${role} desde el ${day}, por empezar`,
    byYou: "lo registraste tú",
    by: (name: string) => `lo registró ${name}`,
    byYour: (name: string) => `te registró ${name}`,
    minor: "menor de edad",
    leaving: (name: string | null) =>
      name === null
        ? "Para dejar la unidad, habla con quien te registró o con la administración."
        : `Para dejar la unidad, habla con quien te registró (${name}) o con la administración.`,
    myLease: (day: string) => `Tu contrato de arriendo va hasta el ${day}.`,
  },
  manage: {
    title: "Personas",
    lead: "Quién vive en tu unidad y qué puedes cambiar tú.",
    addHousehold: "Agregar a alguien del hogar",
    addTenant: "Registrar un arrendatario",
    full: "El hogar ya tiene las 4 personas que permite el conjunto.",
    remove: "Retirar",
    removeLabel: (name: string) => `Retirar a ${name}`,
    confirmRemove: (name: string) =>
      `¿Retirar a ${name} de la unidad? Pierde el acceso ahora mismo y no se puede deshacer.`,
    yesRemove: "Sí, retirar",
    no: "No",
    removed: (name: string) => `Retiraste a ${name} de la unidad.`,
    notes: {
      owner: "Para retirar a un propietario, habla con la administración.",
      leased:
        "Mientras la unidad esté arrendada, el hogar lo registra el arrendatario. Para retirar a un propietario o cancelar el arriendo, habla con la administración.",
      tenant: "Para cambios en el contrato o en los propietarios, habla con la administración.",
      household: "Los cambios los hacen los propietarios, los arrendatarios o la administración.",
    },
  },
  lease: {
    title: "Arriendo",
    until: (day: string) => `Hasta el ${day}`,
    who: (name: string, day: string) => `${name}, desde el ${day}`,
    mine: (day: string) => `Tu contrato empezó el ${day}`,
    states: {
      running: "Vigente",
      ending: "Termina pronto",
      coming: "Por empezar",
      marked: "No se renueva",
    },
    ending: (days: number, day: string) =>
      `${days === 0 ? "Termina hoy." : days === 1 ? "Falta 1 día para que termine." : `Faltan ${String(days)} días para que termine.`} Confirma si lo renuevas: si no haces nada, el ${day} el arrendatario, su hogar y los pases que crearon dejan de tener acceso.`,
    tenantNote: (day: string) =>
      `La renovación la confirma el propietario. Si no se renueva, tu acceso y el de tu hogar terminan el ${day}.`,
    markedNote:
      "Marcaste que no se renueva: nadie puede extenderlo. Termina en la fecha de arriba.",
    extend: "Extender",
    notRenewing: "No renovar",
    dates: "Cambiar fechas",
    confirm: (day: string) =>
      `¿Marcar que el contrato no se renueva? Nadie podrá extenderlo y no se puede deshacer. El ${day} el arrendatario, su hogar y los pases que crearon dejan de tener acceso.`,
    yes: "Sí, no renovar",
    marked: "Marcaste que el contrato no se renueva.",
  },
  form: {
    close: "Cerrar el formulario",
    cancel: "Cancelar",
    saving: "Guardando…",
    age: "Edad",
    adult: "Adulto",
    minor: "Menor de edad",
    minorHint: "Un menor no necesita documento ni correo.",
    fullName: "Nombre completo",
    documentType: "Tipo de documento",
    documentTypes: {
      CC: "Cédula de ciudadanía",
      CE: "Cédula de extranjería",
      TI: "Tarjeta de identidad",
      PA: "Pasaporte",
      PPT: "Permiso por protección temporal",
    },
    documentNumber: "Número de documento",
    documentHint: "Solo la administración puede verlo.",
    email: "Correo",
    emailHint: "La administración le envía la invitación para entrar a la app.",
    start: "Empieza",
    startHint: "Desde hoy hasta 90 días adelante.",
    end: "Termina",
    newEnd: "Nueva fecha de fin",
    endHint: "El contrato termina al final de ese día.",
    errors: {
      name: "Escribe el nombre completo.",
      document: "Escribe el número de documento.",
      email: "Escribe un correo válido.",
      start: "Elige un día desde hoy hasta 90 días adelante.",
      end: "Elige un fin que no sea anterior al inicio.",
      extension: (day: string) => `Elige un día después del ${day}.`,
    },
    household: {
      title: "Agregar al hogar",
      lead: "Quien vive contigo. Un adulto necesita documento y correo; un menor, ninguno.",
      rule: {
        owner: "Quedas como quien lo registró y puedes retirarlo cuando quieras.",
        tenant: "Quedas como quien lo registró. Su acceso termina cuando termine tu contrato.",
      },
      submit: "Agregar al hogar",
      done: (name: string, minor: boolean) =>
        minor
          ? `Agregaste a ${name} al hogar.`
          : `Agregaste a ${name} al hogar. La administración le envía la invitación para entrar a la app.`,
    },
    tenant: {
      title: "Registrar arrendatario",
      lead: "Registra a quien arrienda tu unidad.",
      rule: "Mientras haya un arrendatario, el hogar lo registra él. Quien ya tienes en el hogar se queda.",
      submit: "Registrar arrendatario",
      done: (name: string) =>
        `Registraste a ${name} como arrendatario. La administración le envía la invitación para entrar a la app.`,
    },
    extend: {
      title: "Extender contrato",
      lead: (day: string) => `Hoy termina el ${day}.`,
      rule: "Solo puedes extenderlo antes de que termine.",
      submit: "Extender contrato",
      done: (day: string) => `Extendiste el contrato hasta el ${day}.`,
    },
    dates: {
      title: "Cambiar fechas",
      lead: "El arriendo aún no empieza: puedes moverlo.",
      rule: "Solo se pueden mover las fechas de un arriendo que aún no empieza. El hogar del arrendatario las sigue.",
      submit: "Guardar fechas",
      done: "Cambiaste las fechas del arriendo.",
    },
  },
  visitors: {
    tabs: { create: "Autorizar", list: "Autorizadas" },
    title: "Visitantes",
    lead: "Crea un código para que tu visitante entre sin que la portería llame al citófono.",
    create: "Nuevo visitante",
    kind: "Tipo de autorización",
    qr: "Código de un día",
    pass: "Pase temporal",
    qrHint: "Sirve para una sola entrada, el día que elijas.",
    passHint: (days: number) =>
      days === 1
        ? "Entra y sale las veces que necesite durante 1 día."
        : `Entra y sale las veces que necesite durante ${String(days)} días seguidos.`,
    name: "Nombre del visitante",
    nameHint: "La portería lo verá al escanear el código.",
    nameMissing: "Escribe el nombre del visitante.",
    qrDay: "¿Qué día viene?",
    passDay: "¿Desde qué día?",
    dayHint: "Hasta 7 días adelante.",
    today: "Hoy",
    submitQr: "Crear código",
    submitPass: "Crear pase",
    creating: "Creando…",
    ready: "Listo",
    oneEntry: (day: string) => `Una sola entrada, ${day}`,
    manyEntries: (span: string) => `Entradas y salidas, ${span}`,
    warning: "Quien tenga esta imagen puede entrar. Envíala solo a tu visitante.",
    digits: "Si la cámara de la portería falla, tu visitante dice estos números.",
    qrAlt: (name: string) => `Código QR de ${name}`,
    share: "Compartir",
    shareTitle: (name: string) => `Código de entrada de ${name}`,
    save: "Guardar imagen",
    imageFailed: "No pudimos preparar la imagen. Envía los 6 números o toma una captura.",
    another: "Crear otro",
    active: "Vigentes",
    activeCount: (n: number) => count(n, "vigente", "vigentes"),
    past: "Anteriores",
    pastHint: "Usados, vencidos y anulados",
    pastNote:
      "Un código usado ya no sirve. Las entradas de un pase se ven en Paquetes, en Movimientos.",
    loading: "Cargando los códigos y pases…",
    states: { active: "Vigente", used: "Usado", expired: "Vencido", void: "Anulado" },
    erased: "Visitante con datos borrados",
    qrFor: (day: string) => `Código de un día, ${day}`,
    passFor: (span: string) => `Pase temporal, ${span}`,
    entered: (moment: string) => `Entró ${moment}`,
    was: (day: string) => `Era para ${day}`,
    span: (from: string, to: string) => (from === to ? from : `del ${from} al ${to}`),
    void: "Anular",
    confirmVoid: (kind: "qr" | "pass", name: string) =>
      `¿Anular el ${kind === "qr" ? "código" : "pase"} de ${name}? Ya no podrá entrar con él, y no se puede deshacer.`,
    yesVoid: "Sí, anular",
    no: "No",
    voided: (name: string) => `Anulaste la autorización de ${name}.`,
  },
  packages: {
    title: "Paquetes",
    lead: "Lo que llegó a la portería para tu unidad, y quién entró y salió.",
    leadHousehold: "Lo que llegó a la portería para tu unidad.",
    view: "Qué quieres ver",
    packages: "Paquetes",
    movements: "Movimientos",
    loadingPackages: "Cargando los paquetes…",
    loadingMovements: "Cargando los movimientos…",
    waiting: "En portería",
    toCollect: (n: number) => `${n.toLocaleString("es-CO")} por recoger`,
    nothingWaiting: "No hay paquetes por recoger.",
    anyone: "Lo puede recoger cualquier persona adulta de la unidad.",
    arrived: (moment: string) => `Llegó ${moment}`,
    delivered: "Entregados",
    deliveredPill: "Entregado",
    to: (who: string, moment: string) => `A ${who}, ${moment}`,
    toSomeone: "alguien que ya no está en la unidad",
    toUnknown: "una persona de la unidad",
    emptyPackages: "No hay paquetes todavía",
    emptyPackagesHint: "Cuando la portería reciba uno para tu unidad, aparece aquí.",
    emptyMovements: "Sin movimientos todavía",
    emptyMovementsHint:
      "Aquí verás las entradas y salidas que la portería registre para tu unidad.",
    mailTitular:
      "Cuando llega un paquete, la portería avisa por correo a los propietarios y arrendatarios de la unidad.",
    mailHousehold: "A ti no te llega correo cuando llega un paquete: míralo aquí.",
    since: "Ves lo registrado desde que te vinculaste a la unidad.",
    privacy: "Por privacidad, este registro no muestra nombres ni documentos.",
    log: {
      arrived: "Llegó un paquete",
      handedOver: "Se entregó un paquete",
      entered: "Entró",
      left: "Salió",
      visitor: (verb: string) => `${verb} un visitante`,
      person: (verb: string) => `${verb} una persona de la unidad`,
      how: {
        qr: "Con código de un día",
        pass: "Con pase temporal",
        authorized: "Autorizado por citófono",
      },
    },
    latest: (n: number) => `Mostramos los ${String(n)} más recientes.`,
  },
  days: {
    today: "Hoy",
    yesterday: "Ayer",
    todayAt: (time: string) => `hoy a las ${time}`,
    yesterdayAt: (time: string) => `ayer a las ${time}`,
    dayAt: (day: string, time: string) => `el ${day} a las ${time}`,
  },
  problems: {
    offline: "No pudimos conectar con el servidor. Revisa tu conexión e inténtalo de nuevo.",
    sessionEnded: "Tu sesión terminó. Ingresa de nuevo para continuar.",
    unknown: "No pudimos completar la acción. Inténtalo de nuevo.",
    forbidden: "Tu vínculo con esta unidad no permite hacer o ver esto. Puede que haya cambiado.",
    notFound: "Ya no encontramos esto en tu unidad. Actualizamos la lista.",
    tooMany: "Creaste muchos códigos en poco tiempo. Espera un rato e inténtalo de nuevo.",
    conflict: {
      load: "No pudimos cargar esto. Inténtalo de nuevo.",
      register:
        "No pudimos registrar a esta persona: ya está en la unidad, no quedan cupos o el arriendo se cruza con otro. Revisa la lista; si está bien, habla con la administración.",
      remove: "Ese vínculo ya había cambiado. Mostramos la lista al día.",
      lease:
        "No pudimos cambiar el contrato: ya terminó, se marcó que no se renueva o se cruza con otro arriendo. Mostramos cómo quedó.",
      issue:
        "Llegaste al máximo de autorizaciones vigentes que permite el conjunto. Anula una que ya no uses y vuelve a intentarlo.",
      void: "Esa autorización ya había cambiado. Mostramos la lista al día.",
    } satisfies Record<Action, string>,
    refused: {
      load: "No pudimos cargar esto. Inténtalo de nuevo.",
      register:
        "No pudimos registrar a esta persona. Revisa los datos; si están bien, habla con la administración.",
      remove: "No se puede retirar a esta persona. Habla con la administración.",
      lease: "Esas fechas no se pueden usar para este contrato. Revísalas.",
      issue: "Revisa el nombre y el día: puede ser desde hoy hasta 7 días adelante.",
      void: "No se puede anular esta autorización.",
    } satisfies Record<Action, string>,
  },
} as const;
