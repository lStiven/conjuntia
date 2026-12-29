import type { View } from "./views";

export const texts = {
  open: (view: string) => `Ver como: ${view}`,
  title: "Ver como (solo desarrollo)",
  views: {
    real: { label: "Mi cuenta", hint: "Todo lo que tienes, sin cambios" },
    administrator: { label: "Administrador", hint: "Unidades, residentes, roles y reglas" },
    owner: { label: "Propietario", hint: "Su unidad, visitantes, paquetes y asambleas" },
    tenant: { label: "Arrendatario", hint: "Su unidad, visitantes y paquetes" },
    household: { label: "Miembro del hogar", hint: "Su unidad y paquetes" },
    gatehouse: { label: "Portería", hint: "Entradas y salidas del conjunto" },
    guest: { label: "Invitado", hint: "Una cuenta que aún no está en ningún conjunto" },
  } satisfies Record<View, { label: string; hint: string }>,
  missing: {
    unit: "Tu cuenta no tiene una unidad aquí. Regístrala como propietaria en Unidades.",
    role: "Tu cuenta no administra este conjunto.",
  },
  hour: "Hora del día",
  now: "Ahora",
  note: "Solo cambia lo que ves en esta pestaña. Lo que guardes es real y se hace con los permisos de tu cuenta.",
} as const;
