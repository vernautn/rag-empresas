# Publicar la app gratis

La web va en Vercel, la API en Render, y los datos siguen en Supabase. No hace falta comprar un dominio ni poner una tarjeta. Lleva alrededor de media hora.

| Parte | Dónde | Dirección |
| --- | --- | --- |
| Web | Vercel, plan Hobby | `https://….vercel.app` |
| API | Render, plan Free | `https://….onrender.com` |
| Datos, ingreso y archivos | Supabase, plan Free | La de siempre |
| IA | Gemini, gratis | |

Las claves se copian de tu computadora al panel de Render, y a ningún otro lado: ni al chat, ni a un archivo del repositorio, ni a Vercel.

## Antes de empezar

Todo esto quedó hecho el 29/12/2026: la web está en <https://rag-empresas.vercel.app> y la API en <https://rag-empresas-api.onrender.com>. Los pasos están acá por si hay que repetirlos.

1. La migración `20261228210000_demo.sql` tiene que estar en la base verdadera.
2. La demo tiene que estar cargada. Se carga desde tu computadora, **antes** de publicar la API. Desde `backend/`:

   ```powershell
   .\.venv\Scripts\python -m scripts.demo produccion
   ```

   Si dice que algún documento no se pudo leer, esperá un minuto y volvé a correrlo: sigue desde donde quedó.
3. Lo que se va a publicar tiene que estar en `main`, con la tilde verde en GitHub.

## Paso 1. Supabase

En el [panel de Supabase](https://supabase.com/dashboard), dentro del proyecto `rag-empresas`:

1. **Authentication > Sign In / Providers:** prendé **Allow anonymous sign-ins**. Es lo que deja entrar a la demo sin crear una cuenta.
2. Dejá prendido **Allow new users to sign up**: si lo apagás, tampoco entra nadie a la demo.

## Paso 2. Render

1. Creá una cuenta en [render.com](https://render.com) ingresando con GitHub.
2. En el panel, **New > Blueprint**, y elegí el repositorio `rag-empresas`. Render lee la configuración de `render.yaml`.
3. Te pide tres valores. Los dos primeros están en `backend/.env`, en tu computadora:
   - `SUPABASE_SECRET_KEY`
   - `GEMINI_API_KEY`
   - `FRONTEND_ORIGIN`: la dirección que va a tener la web. Poné `https://rag-empresas.vercel.app`; si después resulta ser otra, se corrige en el paso 4.
4. Confirmá y esperá a que diga **Live**. La primera vez tarda varios minutos.
5. Anotá la dirección que aparece arriba, que termina en `.onrender.com`. Agregale `/health` y abrila: tiene que decir `{"status":"ok"}`.

## Paso 3. Vercel

1. Creá una cuenta en [vercel.com](https://vercel.com) ingresando con GitHub, con el plan **Hobby**.
2. **Add New > Project**, y elegí `rag-empresas`.
3. En **Root Directory** poné `frontend`.
4. En **Environment Variables** pegá esto. La dirección de la API es la del paso 2, sin barra al final; las dos de Supabase ya están:

   ```ini
   NEXT_PUBLIC_API_URL=
   NEXT_PUBLIC_SUPABASE_URL=https://cdxdhwmzuhavvqspccug.supabase.co
   NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=sb_publishable_mde9DVppvKGbUOgbsFje6Q_7QRszHL0
   NEXT_PUBLIC_DEMO=true
   NEXT_PUBLIC_SIGNUP=false
   ```

   Son públicas: las ve cualquiera que abra la web. Acá **no** va ninguna clave que diga `SECRET`, ni la de Gemini.
5. **Create Project** y después **Deploy**, sin agregar ninguna integración. Al terminar, anotá la dirección, que termina en `.vercel.app`.

## Paso 4. Conectar las partes

1. Si la dirección de la web no es la que pusiste en el paso 2: en Render, abrí el servicio, **Environment**, y corregí `FRONTEND_ORIGIN`. Si no coincide, la web dice que no hay conexión con el servidor.
2. En Supabase, **Authentication > URL Configuration**, poné la dirección de la web en **Site URL**, y en **Redirect URLs** agregala terminada en `/**`. Es para el correo de "Olvidé mi contraseña".

## Paso 5. Probar

En una ventana de incógnito:

1. Abrí la web y tocá **Probar la demo**.
2. Preguntá algo, y abrí la fuente de la respuesta.
3. Entrá a Documentos: no tiene que haber botones para subir ni borrar.

Falta un control, que se hace desde tu computadora, en `backend/`, con la dirección de tu API:

```powershell
.\.venv\Scripts\python -m scripts.check_published https://….onrender.com
```

Comprueba que nadie pueda saltear el tope de preguntas. Si no termina en "está bien publicada", no compartas el enlace todavía y pasale a Claude lo que dice.

## Qué esperar del plan gratis

- **La API se duerme** si nadie la usa por 15 minutos, y puede tardar un par de minutos en despertar. La web avisa y espera sola. Antes de mostrarla en una entrevista, abrila un rato antes.
- **Un cambio puede tardar en verse.** Si la API se duerme justo mientras Render publica, puede despertar con la versión anterior, aunque Render ya muestre la nueva como **Live**. Pasó el 29/12/2026. Se arregla sola: cuando se duerme de nuevo, despierta con la nueva.
- **Supabase se pausa** si nadie la usa por una semana. Se despierta desde su panel, con **Restore project**. Antes de mandar tu CV, abrí la demo para comprobar que ande.
- **La IA tiene un tope por día**, que comparten todos. La demo deja hacer 20 preguntas por persona y 150 en total por día. Se cambia en `backend/app/limits.py`.
- **Google puede usar lo que se pregunta** para mejorar sus productos. La demo lo avisa. No cargues documentos verdaderos.
- **Europa:** para ofrecerla a gente de la Unión Europea, Suiza o el Reino Unido, Google pide la versión paga de Gemini.
- **No se pueden crear cuentas:** el correo gratis de Supabase solo le escribe a su dueño. Por eso `NEXT_PUBLIC_SIGNUP=false` saca ese botón.
- **La computadora de Render es chica:** los documentos grandes conviene cargarlos desde la tuya.

## Volver atrás

- **La web o la API anduvieron mal después de un cambio:** en Vercel, **Deployments**, elegí la anterior y **Promote to Production**. En Render, **Rollback** al lado de la anterior; eso apaga las actualizaciones automáticas hasta que las vuelvas a prender.
- **Sacar la demo de internet:** en Render, **Settings > Suspend Web Service**. En Supabase, apagá **Allow anonymous sign-ins**.
