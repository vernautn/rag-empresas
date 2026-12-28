import { PASSWORD_HELP } from "./password";

const MESSAGES: Record<string, string> = {
  invalid_credentials: "El correo o la contraseña no coinciden.",
  email_not_confirmed: "Falta confirmar tu correo. Buscá el enlace que te mandamos.",
  user_already_exists: "Ya hay una cuenta con ese correo. Ingresá con tu contraseña.",
  email_exists: "Ya hay una cuenta con ese correo. Ingresá con tu contraseña.",
  weak_password: `Esa contraseña es muy débil. ${PASSWORD_HELP}`,
  same_password: "Esa ya es tu contraseña. Elegí una distinta.",
  email_address_invalid: "Ese correo no es válido. Revisá que esté bien escrito.",
  signup_disabled: "El registro está cerrado por ahora.",
  email_address_not_authorized: "Por ahora no se pueden crear cuentas nuevas.",
  anonymous_provider_disabled: "La demo no está disponible por ahora.",
  over_email_send_rate_limit: "Se mandaron muchos correos seguidos. Probá de nuevo en una hora.",
  over_request_rate_limit: "Hubo muchos intentos seguidos. Esperá unos minutos.",
  otp_expired: "Ese enlace venció o ya se usó. Pedí uno nuevo.",
};

export const authMessage = (code: string | undefined) =>
  MESSAGES[code ?? ""] ?? "No se pudo completar. Revisá tu conexión y probá de nuevo.";
