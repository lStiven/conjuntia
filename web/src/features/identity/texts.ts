/** Every text of the sign-in and the account start screens, in one place so it can be reviewed. */

/** "1 minuto", "12 minutos": the wait the backend asks for, rounded up to whole minutes. */
export function waitText(seconds: number): string {
  const minutes = Math.max(1, Math.ceil(seconds / 60));
  return minutes === 1 ? "1 minuto" : `${String(minutes)} minutos`;
}

export const texts = {
  login: {
    title: "Ingresar a Mi Conjunto",
    email: "Correo electrónico",
    emailPlaceholder: "nombre@correo.com",
    password: "Contraseña",
    submit: "Ingresar",
    submitting: "Ingresando…",
    invited:
      "¿Te invitaron a un conjunto? Primero crea tu contraseña con el enlace que llegó a tu correo.",
    problems: {
      wrongCredentials:
        "El correo o la contraseña no son correctos. Revísalos e inténtalo de nuevo.",
      tooManyAttempts: (wait: string) =>
        `Hubo demasiados intentos fallidos. Podrás volver a intentarlo en ${wait}.`,
      tooManyAttemptsNoWait:
        "Hubo demasiados intentos fallidos. Espera unos minutos antes de volver a intentarlo.",
      invalidInput:
        "Revisa los datos: el correo debe ser una dirección válida y la contraseña no puede ir vacía.",
      offline: "No pudimos conectarnos con el servidor. Revisa tu conexión e inténtalo de nuevo.",
      unexpected: "Algo salió mal de nuestro lado. Inténtalo de nuevo en un momento.",
    },
  },
  account: {
    loading: "Cargando tu cuenta…",
    greeting: (firstName: string) => `Hola, ${firstName}`,
    platformAdministrator: "Administras la plataforma",
    nextSteps:
      "Las pantallas de tu conjunto llegan con el hito 8 (personas, roles y permisos). Por ahora puedes comprobar que tu sesión funciona.",
    signOut: "Cerrar sesión",
    signingOut: "Cerrando sesión…",
    signOutFailed: "No pudimos cerrar la sesión. Inténtalo de nuevo.",
    sessionEnded: "Tu sesión terminó. Ingresa de nuevo para continuar.",
    signIn: "Ingresar",
    loadFailed: "No pudimos cargar tu cuenta. Inténtalo de nuevo.",
    retry: "Reintentar",
  },
} as const;
