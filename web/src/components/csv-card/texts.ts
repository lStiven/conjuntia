/** The texts every CSV card shares; what the file does is said by its screen. */
export const texts = {
  file: "Archivo CSV",
  choose: "Qué quieres hacer",
  columns: "Qué va en cada columna",
  change: "Cambiar",
  changeFile: (name: string) => `Cambiar el archivo ${name}`,
  corrected: "Elegir el archivo corregido",
  another: "Usar otro archivo",
  sending: "Enviando…",
  signIn: "Ingresar",
  more: (n: number) => `Y ${n.toLocaleString("es-CO")} más.`,
  row: (line: number) => `Fila ${line.toLocaleString("es-CO")}:`,
  badRows: (n: number) =>
    n === 1 ? "Una fila tiene un error." : `${n.toLocaleString("es-CO")} filas tienen errores.`,
  truncated: "Hay más errores; se muestran los primeros.",
  detail: "detalle técnico",
  columnCount: (found: number, expected: number) =>
    `tiene ${String(found)} ${found === 1 ? "columna" : "columnas"} y deben ser ${String(expected)}.`,
  hidden: "tiene un carácter que no se ve. Escribe la fila de nuevo.",
  openQuote:
    "hay unas comillas sin cerrar o un salto de línea dentro de una celda. Las filas que siguen no se revisaron.",
  unreadable: {
    encoding:
      "No pudimos leer el archivo. En Excel, guárdalo como «CSV UTF-8 (delimitado por comas)».",
    header: (keys: string) =>
      `La primera fila no es la de la plantilla. Debe tener estas columnas, en este orden: ${keys}.`,
    empty: "El archivo no tiene filas para leer.",
  },
} as const;
