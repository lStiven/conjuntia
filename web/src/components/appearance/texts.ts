import type { Theme } from "./appearance";

export const texts = {
  title: "Apariencia",
  themes: { light: "Claro", dark: "Oscuro" } satisfies Record<Theme, string>,
  pause: "Pausar el movimiento del paisaje",
  resume: "Reanudar el movimiento del paisaje",
} as const;
