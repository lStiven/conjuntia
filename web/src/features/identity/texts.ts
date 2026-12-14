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
    showPassword: "Mostrar",
    hidePassword: "Ocultar",
    forgotten:
      "¿No puedes entrar? Esta página aún no recupera contraseñas: habla con la administración de tu conjunto.",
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
    signOut: "Cerrar sesión",
    signingOut: "Cerrando sesión…",
    signOutFailed: "No pudimos cerrar la sesión. Inténtalo de nuevo.",
  },
  activate: {
    title: "Crea tu contraseña",
    intro: "Con ella entrarás a Mi Conjunto. Usa al menos 12 caracteres: una frase larga sirve.",
    password: "Contraseña",
    confirm: "Repite la contraseña",
    submit: "Crear contraseña",
    submitting: "Creando…",
    mismatch: "Las contraseñas no coinciden.",
    done: (name: string) => `Listo, ${name}. Tu contraseña quedó creada.`,
    signIn: "Ingresar",
    missingToken:
      "Este enlace está incompleto. Abre el enlace del correo de invitación tal como llegó.",
    problems: {
      invalidInvitation:
        "Este enlace ya no sirve: venció, ya se usó o fue reemplazado por una invitación más reciente. Pídele a la administración que te invite de nuevo.",
      alreadyHasAccount: "Ya tienes una cuenta con este correo. Ingresa con tu contraseña.",
      weakPassword: "La contraseña debe tener entre 12 y 128 caracteres.",
      offline: "No pudimos conectarnos con el servidor. Revisa tu conexión e inténtalo de nuevo.",
      unexpected: "Algo salió mal de nuestro lado. Inténtalo de nuevo en un momento.",
    },
  },
} as const;
