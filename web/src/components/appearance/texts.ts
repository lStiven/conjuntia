import type { Palette, Theme } from "./appearance";

export const texts = {
  toggle: "Cambiar entre día y noche",
  open: "Apariencia: tema y colores",
  themeTitle: "Tema",
  paletteTitle: "Paleta de colores",
  themes: { light: "Día", dark: "Noche", system: "Sistema" } satisfies Record<Theme, string>,
  palettes: {
    senal: "Señal",
    petroleo: "Petróleo",
    grafito: "Grafito",
    violeta: "Violeta",
  } satisfies Record<Palette, string>,
} as const;

/** Day accent of each palette, shown as its swatch whatever the current theme. */
export const swatches = {
  senal: "#3347e6",
  petroleo: "#0b6b7c",
  grafito: "#1a1917",
  violeta: "#5440d6",
} as const satisfies Record<Palette, string>;
