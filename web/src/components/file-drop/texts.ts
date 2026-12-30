const SIZE = new Intl.NumberFormat("es-CO", { maximumFractionDigits: 1 });

/** "48 KB", "2,4 MB": the size of a file in words a person reads. */
export function sizeText(bytes: number): string {
  if (bytes < 1024) {
    return `${String(bytes)} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${SIZE.format(Math.max(1, Math.round(bytes / 1024)))} KB`;
  }
  return `${SIZE.format(bytes / (1024 * 1024))} MB`;
}

export const texts = {
  rest: "Arrastra el archivo aquí o elígelo",
  choose: "Elegir archivo",
  restHint: (type: string) => `Solo archivos ${type}`,
  over: "Suéltalo aquí",
  overHint: (type: string) => `Es un ${type}: se puede cargar`,
  wrongType: (type: string) => `Este archivo no es un ${type}`,
  wrongTypeHint: (type: string) => `Si lo sueltas se rechaza; elige un archivo ${type}`,
  onlyOne: "Suelta un solo archivo",
  onlyOneHint: "Esta carga recibe un archivo a la vez",
  reading: "Leyendo en el navegador",
  ready: "Listo para enviar",
  readFailed: "No pudimos leerlo: puede que se haya movido o cambiado.",
  notThisType: (type: string) => `No es un archivo ${type}.`,
  tooLarge: (size: string, max: string) => `Pesa ${size}; el máximo es ${max}.`,
  percent: (value: number) => `${String(value)} %`,
  cancel: "Cancelar",
  retry: "Reintentar",
  remove: "Quitar",
  readingOf: (name: string) => `Lectura de ${name}`,
  removeFile: (name: string) => `Quitar ${name}`,
  cancelFile: (name: string) => `Cancelar la lectura de ${name}`,
  retryFile: (name: string) => `Reintentar la lectura de ${name}`,
} as const;
