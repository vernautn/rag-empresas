/** Lo que tiene que tener una contraseña nueva. Supabase lo vuelve a revisar al guardarla. */
export const PASSWORD_HELP = "Al menos 8 caracteres, con letras y números.";

export const newPasswordRules = {
  minLength: 8,
  pattern: "(?=.*[a-zA-Z])(?=.*[0-9]).*",
  title: PASSWORD_HELP,
};
