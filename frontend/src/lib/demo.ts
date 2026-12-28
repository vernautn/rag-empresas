/** Publicada, cualquiera puede probar una empresa inventada sin crear una cuenta. */
export const DEMO = process.env.NEXT_PUBLIC_DEMO === "true";

/** Una cuenta nueva se confirma por correo. Donde no hay cómo mandarlo, la web no la ofrece. */
export const SIGNUP = process.env.NEXT_PUBLIC_SIGNUP !== "false";

/** Las responden los documentos de backend/scripts/demo_documents.py. */
export const DEMO_QUESTIONS = [
  "¿Cuándo vence el alquiler del depósito y con cuánto tiempo hay que avisar para renovarlo?",
  "Tengo 6 años en la empresa. ¿Cuántos días de vacaciones me corresponden?",
  "Armá un Excel con todos los vencimientos",
  "Compará las dos propuestas de limpieza",
];
