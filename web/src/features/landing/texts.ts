/**
 * Every text of the public page, in one place so it can be reviewed. It never describes planned
 * behavior as working: each feature that has not landed names the milestone that brings it, and
 * the status table follows ROADMAP.md (update both together, with the date it was measured).
 */
import type { IconName } from "./Icon";

export const STATUS_MEASURED_ON = "10 de diciembre de 2026";

export const texts = {
  sections: [
    { id: "resuelve", label: "Qué resuelve" },
    { id: "dia", label: "Un día en el conjunto" },
    { id: "empezar", label: "Cómo empezar" },
    { id: "estado", label: "Estado del proyecto" },
  ],
  hero: {
    title: "Tu conjunto, fuera del cuaderno y del grupo de WhatsApp",
    lead: "Mi Conjunto es la aplicación donde residentes, administración y portería resuelven en el celular lo que hoy resuelven con llamadas, papeles y chats. Hecha para conjuntos residenciales en Colombia.",
    signIn: "Ingresar",
    demo: "Quiero una demo",
    illustration:
      "Ilustración de cuatro avisos que recibiría una persona en un día: un visitante, un paquete, una reserva y una asamblea",
    caption:
      "Así se verá cuando esté terminado. Qué funciona hoy y qué falta está al final de esta página.",
  },
  notes: [
    {
      icon: "qr",
      title: "Entró tu visitante",
      text: "Camilo Pérez, Torre 2, apto 304",
      time: "7:41 a. m.",
    },
    { icon: "box", title: "Tienes un paquete", text: "Retíralo en portería", time: "11:15 a. m." },
    {
      icon: "calendar-check",
      title: "Reserva aprobada",
      text: "Salón social, sábado 6:00 p. m.",
      time: "4:02 p. m.",
    },
    {
      icon: "vote",
      title: "Asamblea: tu voto cuenta",
      text: "Quedan 3 días para votar",
      time: "7:00 p. m.",
    },
  ] satisfies readonly { icon: IconName; title: string; text: string; time: string }[],
  quick: {
    title: "En pocas palabras",
    items: [
      {
        icon: "qr",
        verb: "Dejar entrar",
        text: "Visitantes con un código, sin llamar al apartamento.",
      },
      { icon: "bell", verb: "Avisar", text: "Paquetes y comunicados directo al celular." },
      { icon: "calendar", verb: "Reservar", text: "El salón social y otras zonas, sin cruces." },
      { icon: "check", verb: "Decidir", text: "Asambleas y votos, aunque no puedas ir." },
      { icon: "wrench", verb: "Pedir", text: "Arreglos y solicitudes, con seguimiento." },
    ] satisfies readonly { icon: IconName; verb: string; text: string }[],
  },
  roles: {
    title: "Una aplicación, tres maneras de usarla",
    lead: "Cada persona ve solo lo suyo: lo que necesita para vivir, administrar o cuidar la entrada del conjunto.",
    items: [
      {
        title: "Residentes",
        lead: "Lo del día a día, desde el celular.",
        points: [
          "Invita a un visitante con un código y ve cuándo entra.",
          "Entérate cuando llega un paquete.",
          "Pide el salón social y recibe la respuesta.",
          "Vota en la asamblea sin tener que ir.",
        ],
      },
      {
        title: "Administración",
        lead: "Las cuentas claras y menos persecución.",
        points: [
          "Registra unidades y personas, con cada cambio anotado.",
          "Avisa por correo a todo el conjunto.",
          "Aprueba o rechaza reservas con su motivo.",
          "Convoca asambleas y guarda el acta.",
        ],
      },
      {
        title: "Portería",
        lead: "Rápido, aunque haya fila de visitantes.",
        points: [
          "Valida un código en segundos.",
          "Ve a qué unidad va cada persona.",
          "Registra los paquetes que llegan.",
          "Funciona bien en el celular, con una sola mano.",
        ],
      },
    ],
  },
  day: {
    title: "Un día en el conjunto",
    lead: "Cuatro momentos que hoy se resuelven con llamadas, mensajes y papel.",
    scenes: [
      {
        id: "visitante",
        time: "7:40",
        period: "a. m.",
        title: "Llega un visitante y nadie tiene que llamar al apartamento",
        text: "Tu vecina genera un código desde el celular. La portería lo escanea, ve a qué unidad va y deja entrar a Camilo una sola vez.",
        state: "Funciona en el servidor, la pantalla llega después",
      },
      {
        id: "paquete",
        time: "11:15",
        period: "a. m.",
        title: "Llega un paquete y te enteras antes de bajar",
        text: "La portería lo registra al recibirlo. A ti te llega el aviso al celular, así no tienes que preguntar si ya llegó.",
        state: "Funciona en el servidor, la pantalla llega después",
      },
      {
        id: "reserva",
        time: "4:00",
        period: "p. m.",
        title: "El salón social del sábado queda reservado sin cruces",
        text: "Ves qué horarios están libres, pides el tuyo y la administración responde con su motivo. Nunca dos reservas en la misma hora.",
        state: "Se construye en el hito 13: reservas",
      },
      {
        id: "asamblea",
        time: "7:00",
        period: "p. m.",
        title: "La asamblea se vota desde la casa y queda el acta",
        text: "Cada unidad vota una vez y su voto pesa según su coeficiente, como pide la Ley 675. Ves el resultado al momento y el acta queda lista.",
        state: "Funciona en el servidor, la pantalla llega después",
      },
    ],
  },
  visuals: {
    visit: {
      label:
        "Pase de visitante con código QR, válido hoy, para Camilo Pérez en la Torre 2, apartamento 304, ya utilizado a las 7:41",
      heading: "Pase de visitante",
      name: "Camilo Pérez",
      unit: "Torre 2, apartamento 304",
      validity: "Válido hoy, una sola entrada",
      used: "Usado a las 7:41 a. m. en la portería principal",
    },
    parcels: {
      label:
        "Lista de paquetes: uno recibido a las 11:15 para el apartamento 304 y uno entregado ayer",
      heading: "Paquetes de tu unidad",
      received: "Paquete recibido en portería",
      receivedWhen: "Hoy, 11:15 a. m. Pendiente de retirar",
      delivered: "Sobre entregado",
      deliveredWhen: "Ayer, 5:30 p. m. Retirado por ti",
    },
    booking: {
      label:
        "Calendario del salón social con horarios libres, ocupados y el del sábado a las 6 de la tarde aprobado para ti",
      heading: "Salón social, esta semana",
      days: ["Lun", "Mar", "Mié", "Jue", "Sáb"],
      approved: "Aprobada para el sábado, 6:00 p. m.",
    },
    vote: {
      label:
        "Votación de ejemplo: aprobar el presupuesto, con la mayoría a favor y quórum alcanzado",
      heading: "Pregunta 3 de 5",
      question: "¿Aprobamos el presupuesto del próximo año?",
      options: [
        { name: "A favor", share: 68 },
        { name: "En contra", share: 24 },
        { name: "En blanco", share: 8 },
      ],
      quorum: "Quórum alcanzado",
    },
  },
  start: {
    title: "Cómo se empieza hoy",
    lead: "Esta parte ya existe en el servidor y la prepara el equipo de Mi Conjunto con la administración. Las pantallas para hacerla por cuenta propia llegan pronto, y con ella el conjunto queda listo antes de que lleguen las demás funciones.",
    available: "Funciona en el servidor, sin pantalla todavía",
    steps: [
      {
        title: "Se registra el conjunto",
        text: "La administración da de alta la comunidad con su NIT y carga las unidades desde un archivo CSV.",
      },
      {
        title: "Se invita a las personas",
        text: "Cada persona recibe un correo con un enlace personal, que dura 72 horas.",
      },
      {
        title: "Cada quien crea su contraseña",
        text: "Abre el enlace, define su contraseña y después ingresa con su correo.",
      },
    ],
  },
  status: {
    title: "Qué funciona y qué viene",
    lead: `Medido el ${STATUS_MEASURED_ON}, según la hoja de ruta del proyecto. Lo disponible ya funciona en el servidor y sus pantallas se agregan poco a poco; nada de lo que está en la columna derecha funciona todavía.`,
    todayTitle: "Funciona hoy",
    today: [
      "Cuentas, ingreso e invitaciones por correo",
      "Registro de conjuntos",
      "Unidades, coeficientes y reglas de cada conjunto",
      "Avisos por correo con reintentos",
      "Personas de cada unidad, roles y permisos",
      "Cartera pendiente de cada unidad, sin manejar dinero",
      "Portería en el servidor: códigos QR, pases, paquetes y registro de entradas",
      "Asambleas en el servidor: convocatoria, asistencia, poderes, votos por coeficiente y acta en PDF",
    ],
    available: "Disponible",
    nextTitle: "En camino",
    next: [{ name: "Sorteos, reservas y solicitudes", when: "Hitos 12 a 14" }],
  },
  demo: {
    title: "¿Administras un conjunto? Cuéntanos del tuyo",
    lead: "Déjanos el nombre del conjunto y cuántas unidades tiene, y te mostramos lo que ya está disponible.",
    name: "Tu nombre",
    email: "Correo electrónico",
    community: "Nombre del conjunto",
    units: "Número de unidades",
    submit: "Solicitar demo",
    notSent:
      "Todavía no se envía nada: el servicio que recibe estas solicitudes aún no existe. Cuando esté listo, este aviso desaparece.",
  },
  footer: {
    brand: "Mi Conjunto, administración de conjuntos residenciales.",
    law: "Pensado para la Ley 675 de 2001.",
  },
} as const;
