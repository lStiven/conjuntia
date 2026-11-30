// Applies the stored appearance before the first paint, so a choice that differs from the
// system theme never flashes. A classic script in <head>, served by the app itself, so the CSP
// stays strict (no inline script). Same keys and values as
// src/components/appearance/appearance.ts; a test checks that both agree.
try {
  const theme = localStorage.getItem("mi-conjunto.theme");
  const palette = localStorage.getItem("mi-conjunto.palette");
  const { dataset } = document.documentElement;
  if (theme === "light" || theme === "dark") {
    dataset.theme = theme;
  }
  if (palette === "petroleo" || palette === "grafito" || palette === "violeta") {
    dataset.palette = palette;
  }
} catch {
  // Storage blocked: the app falls back to the system theme and Señal.
}
