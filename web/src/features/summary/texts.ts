import { withComma } from "../communities";
import type { EndingRole } from "./matters";

const n = (value: number) => value.toLocaleString("es-CO");
const WEEKDAY = new Intl.DateTimeFormat("es-CO", { weekday: "long", timeZone: "UTC" });

/** "el domingo 27": enough for a day at most a week away. */
function nearDay(isoDay: string): string {
  const date = new Date(`${isoDay}T12:00:00Z`);
  return `el ${WEEKDAY.format(date)} ${date.getUTCDate().toString()}`;
}

/** Roles named in the summary; the rest are only counted. */
const NAMED_ROLES = 3;

/** Every text of the administrator's summary, for review. */
export const texts = {
  matters: "Asuntos por resolver",
  atHand: "A la mano",
  more: "Más del conjunto",
  title: {
    loading: "Revisando tu conjunto",
    matters: (count: number) =>
      count === 1 ? "1 asunto por resolver" : `${n(count)} asuntos por resolver`,
    calm: "Nada por resolver",
    setup: "Deja listo tu conjunto",
    unknown: "No pudimos revisar todo el conjunto",
  },
  lead: {
    blocked: "Primero, lo que frena una asamblea.",
    matters: "Lo que pide tu atención en el conjunto.",
    partial: "Hay algo más que no pudimos revisar.",
    unknown: "Inténtalo de nuevo en un momento.",
    calm: "Esto es lo que revisamos hoy.",
    setup: "Empieza por las unidades: lo demás se apoya en ellas.",
    owners: "Las unidades ya están. Siguen los propietarios.",
  },
  loading: "Cargando el resumen del conjunto",
  retry: "Reintentar",
  sessionEnded: "Tu sesión terminó. Ingresa de nuevo para continuar.",
  signIn: "Ingresar",
  coefficients: {
    title: "Los coeficientes no suman 100 %",
    gap: (gap: string, below: boolean) => `${below ? "Faltan" : "Sobran"} ${withComma(gap)} %`,
    blocked: (tolerance: string) =>
      `, y el conjunto tolera ±${withComma(tolerance)} %. Así no se puede abrir una asamblea.`,
    /** For whoever may not read the rules. */
    unjudged: ". Quien configura el conjunto puede ver si está dentro de la tolerancia.",
    unreadable: "No pudimos calcular el total de coeficientes",
    unreadableText: "Algún coeficiente no tiene el formato esperado.",
    action: "Revisar unidades",
    calmTolerated: "El total de coeficientes está dentro de la tolerancia del conjunto.",
    calmExact: "Los coeficientes suman 100 %.",
  },
  accounts: {
    title: (without: number) => (without === 1 ? "Persona sin cuenta" : "Personas sin cuenta"),
    text: (without: number, adults: number) =>
      without === 1
        ? `Está registrada, pero todavía no puede entrar. Es 1 de ${n(adults)} ${adults === 1 ? "adulto" : "adultos"}.`
        : `Están registradas, pero todavía no pueden entrar. Son ${n(without)} de ${n(adults)} adultos.`,
    calm: "Todos los adultos registrados tienen cuenta.",
  },
  roles: {
    title: (count: number) =>
      count === 1
        ? "Rol que termina en los próximos 7 días"
        : "Roles que terminan en los próximos 7 días",
    text: (ending: readonly EndingRole[]) => {
      const named = ending
        .slice(0, NAMED_ROLES)
        .map((role) =>
          [role.person, role.role, nearDay(role.lastDay)].filter((part) => part !== "").join(", "),
        );
      const rest = ending.length - named.length;
      return `${named.join(". ")}${rest > 0 ? `. Y ${n(rest)} más` : ""}.`;
    },
    calm: "Ningún rol termina en los próximos 7 días.",
  },
  failed: {
    coefficients: {
      title: "No pudimos revisar los coeficientes",
      text: "El total puede no sumar 100 % y no aparecer aquí.",
    },
    accounts: {
      title: "No pudimos revisar las personas",
      text: "Puede haber personas sin cuenta que no aparecen aquí.",
    },
    roles: {
      title: "No pudimos revisar los roles",
      text: "Puede haber roles por terminar que no aparecen aquí.",
    },
  },
  see: { units: "Ver unidades", people: "Ver residentes", roles: "Ver roles" },
  setup: {
    units: {
      title: "Carga las unidades",
      text: "Un archivo CSV con torre, número y coeficiente, según el reglamento de propiedad horizontal.",
      action: "Cargar unidades",
      done: (count: number) =>
        count === 1 ? "Hecho: 1 unidad cargada." : `Hecho: ${n(count)} unidades cargadas.`,
    },
    owners: {
      title: "Registra a los propietarios",
      text: "Se registran en cada unidad, por eso primero van las unidades. Cada uno recibe su invitación por correo.",
      action: "Registrar propietarios",
    },
    staff: {
      title: "Da un rol a tu personal",
      text: "Por ejemplo, portería. Cada persona ve solo lo que su rol permite.",
      action: "Asignar rol",
    },
    rules: "Las reglas del conjunto ya tienen valores iniciales.",
    rulesLink: "Revisar las reglas",
  },
  finder: {
    title: "Ir a una unidad",
    hint: "Personas, coeficiente e historial de la unidad.",
    tower: "Torre",
    number: "Número",
    open: "Abrir unidad",
    missing: "Escribe la torre y el número.",
    notFound: (tower: string, number: string) =>
      `No hay una unidad ${number} en la torre ${tower}. Revisa los datos.`,
    failed: "No pudimos cargar las unidades para buscar en ellas.",
  },
  facts: {
    title: "Tu conjunto",
    units: "Unidades",
    adults: "Adultos registrados",
    /** Never "menores" (author, 2026-12-12): the backend counts them and does not name them. */
    household: "Personas más del núcleo familiar",
    lastChange: "Último cambio de reglas",
    noChanges: "Sin cambios",
    unavailable: "No disponible",
    count: n,
  },
  samples: {
    title: "Vista previa de lo que viene",
    hint: "Secciones que aún no están conectadas, con datos de ejemplo",
  },
} as const;
