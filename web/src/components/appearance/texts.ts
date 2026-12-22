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

/** The colors of one mode of a palette, as its miniature draws them. */
export interface MiniColors {
  readonly bg: string;
  readonly surface: string;
  readonly ink: string;
  readonly accent: string;
  readonly support: string;
}

/**
 * Each palette's miniature (design roadmap 2.8): a small screen in day and in night, drawn with
 * the palette's own background, card, ink, accent and support color, so a person chooses by
 * seeing the result whatever the current theme. The values repeat `src/styles/tokens.css`, and
 * `tokens.test.ts` fails if they disagree.
 */
export const swatches = {
  senal: {
    day: {
      bg: "#eceff7",
      surface: "#f8f9fd",
      ink: "#161b2e",
      accent: "#3347e6",
      support: "#b93c0a",
    },
    night: {
      bg: "#0c1020",
      surface: "#141a2d",
      ink: "#e8ebf5",
      accent: "#8a97ff",
      support: "#ff9a62",
    },
  },
  petroleo: {
    day: {
      bg: "#e4efed",
      surface: "#f5fbfa",
      ink: "#0f2624",
      accent: "#0a6878",
      support: "#ad2d63",
    },
    night: {
      bg: "#061715",
      surface: "#0d221f",
      ink: "#e3f1ef",
      accent: "#4fc3d4",
      support: "#ff8ab8",
    },
  },
  grafito: {
    day: {
      bg: "#efede8",
      surface: "#faf9f6",
      ink: "#1a1917",
      accent: "#1a1917",
      support: "#2a56bd",
    },
    night: {
      bg: "#0f0f0e",
      surface: "#1a1a18",
      ink: "#eeede8",
      accent: "#eeede8",
      support: "#93b3ff",
    },
  },
  violeta: {
    day: {
      bg: "#eeebf7",
      surface: "#fbfaff",
      ink: "#1c1830",
      accent: "#5440d6",
      support: "#0d6e66",
    },
    night: {
      bg: "#100c1f",
      surface: "#19142c",
      ink: "#eeebf8",
      accent: "#a79cff",
      support: "#5fd4c4",
    },
  },
} as const satisfies Record<Palette, { day: MiniColors; night: MiniColors }>;
