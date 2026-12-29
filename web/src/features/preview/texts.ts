/** Every text of the preview screens' frame, for review. The example data is in `data.ts`. */
export const texts = {
  banner: {
    title: "Vista previa con datos de ejemplo.",
    body: "Esta pantalla todavía no está conectada al sistema: nada de lo que ves aquí es real, se guarda ni se envía.",
  },
  cards: "Tarjetas del inicio",
  sampleTag: "Ejemplo",
  sampleNote:
    "Las tarjetas marcadas como «Ejemplo» muestran datos ficticios de secciones que aún no están conectadas.",
  disabledAction: "Disponible cuando la pantalla esté conectada",
  notFound: "No encontramos esta página.",
  back: "Volver al inicio",
  splitLabel: (good: number, owed: number) =>
    `${good.toLocaleString("es-CO")} unidades al día y ${owed.toLocaleString("es-CO")} con pendientes`,
} as const;
