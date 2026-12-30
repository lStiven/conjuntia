/** The texts every CSV card shares; what the file does is said by its screen. */
export const texts = {
  file: "Archivo CSV",
  noFile: "Elige un archivo CSV antes de enviarlo.",
  sending: "Enviando…",
  signIn: "Ingresar",
  rejectedList: "Corrige estas filas y vuelve a enviar el archivo:",
  truncated: "Hay más errores; se muestran los primeros.",
  row: (line: number) => `Línea ${String(line)}`,
  detail: "detalle técnico",
} as const;
