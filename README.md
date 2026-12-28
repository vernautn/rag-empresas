# RAG Empresas

Plataforma para que las empresas suban sus documentos (PDF, Word, Excel, PowerPoint, imágenes, etc.) y hagan preguntas sobre su contenido.

> Estado: funciona en local, con login, recuperación de contraseña, alta de empresa, invitaciones, subida y borrado de documentos y chats guardados que recuerdan lo anterior y muestran sus fuentes. Los documentos se pueden ordenar en carpetas, y las privadas las ven solo los administradores y las personas elegidas. Quien pierde el acceso a una deja de ver también las respuestas y los archivos que citan sus documentos, y la IA deja de tenerlos en cuenta; si lo recupera, vuelven a aparecer. Cada chat puede responder con todos los documentos o solo con algunos. También arma archivos de Word, Excel y PDF a pedido, leyendo los documentos completos (hasta unos 200 mil caracteres por archivo). Recibe PDF, Word (.docx), Excel (.xlsx), PowerPoint (.pptx), CSV, TXT, PNG, JPG y WEBP (hasta 20 MB), lee imágenes y páginas escaneadas con OCR (hasta 50 páginas escaneadas por PDF). Falta publicarlo en internet, que incluye configurar un servicio propio de correo: el de prueba de Supabase manda muy pocos mensajes por hora.

## Stack

- **Backend:** Python + FastAPI (`backend/`)
- **Frontend:** TypeScript + Next.js (`frontend/`)
- **Base de datos, login y archivos:** Supabase (Postgres + pgvector). Migraciones en `supabase/migrations/`.
- **IA (para pruebas):** Gemini, aislado en `backend/app/ai.py`. En el plan gratis, Google puede usar el contenido para mejorar sus productos: no subir documentos confidenciales.

## Desarrollo

Requiere Python 3.13+, Node.js y, para el entorno de pruebas, Docker Desktop. Los comandos son para PowerShell.

Hay dos entornos, que pueden estar prendidos a la vez:

| | Web | API | Datos | Claves |
| --- | --- | --- | --- | --- |
| `pruebas` | http://localhost:3010 | http://localhost:8010 | Inventados, en esta computadora | `backend/.env.pruebas` y `frontend/.env.pruebas`, que se escriben solos |
| `produccion` | http://localhost:3000 | http://localhost:8000 | **Los verdaderos**, en Supabase | `backend/.env` y `frontend/.env.local` |

`APP_ENV` dice cuál se usa, y los comandos de abajo ya lo definen. Sin `APP_ENV`, no arranca ni la API ni la web. Con `APP_ENV=pruebas`, las dos se niegan a arrancar si las direcciones no son de esta computadora.

### Instalar

Una sola vez, desde la raíz del repo:

```powershell
npm install                      # la herramienta de Supabase
npm --prefix frontend install
python -m venv backend\.venv
.\backend\.venv\Scripts\python -m pip install -r backend\requirements.txt
```

Las librerías de Python están fijadas en `backend/requirements.txt`, para que esta computadora y GitHub usen las mismas. Para actualizarlas: con [uv](https://docs.astral.sh/uv/) instalado, desde `backend/`, corré el comando que está al principio de ese archivo con `--upgrade` al final, volvé a instalar y corré todos los tests.

### Entorno de pruebas

Con Docker Desktop abierto, desde `backend/`:

```powershell
.\.venv\Scripts\python -m scripts.local_env crear    # crea todo desde cero; si ya existía, lo borra antes
.\.venv\Scripts\python -m scripts.local_env borrar   # borra todos los datos de pruebas
```

La primera vez descarga las imágenes, que ocupan unos 5 GB en el disco; después tarda alrededor de un minuto. Las personas, contraseñas y documentos inventados están en `backend/scripts/sample_data.py`.

- **Prender la app:** `.\.venv\Scripts\python scripts\serve.py pruebas` desde `backend/`, y `npm run dev:pruebas` desde `frontend/`.
- **Reiniciar la web:** el control que evita mezclar los entornos corre al arrancar. Si agregás una variable `NEXT_PUBLIC_*` a `frontend/.env.local` con `dev:pruebas` prendido, reinicialo.
- **Correos:** no salen de esta computadora. Se leen en http://localhost:54324.
- **IA:** para preguntar o subir documentos, poné en `backend/.env.pruebas` una clave de Gemini que no sea la de producción. Volver a crear el entorno la conserva.
- **IA simulada:** con `$env:SIMULATED_AI = "true"` antes de prender la API, no hace falta clave ni se gasta cupo. No entiende lo que lee: contesta copiando el renglón más parecido a la pregunta, y cada respuesta empieza con `[IA simulada]`. En producción, la API no arranca si se la piden.
- **Apagar Supabase sin borrar nada:** `npx supabase stop` desde la raíz, y `npx supabase start` para volver a prenderlo.
- **Red:** Docker abre los puertos 54321, 54322 y 54324 a toda la red, con claves que son iguales en cualquier computadora. Quien esté en la misma red puede leer y cambiar esos datos y, desde ahí, llegar a otros servicios de esta computadora. No cargues datos verdaderos y, en una red ajena, apagalo con `npx supabase stop`.

### Backend

Desde `backend/`:

```powershell
Copy-Item .env.example .env   # completar las claves
.\.venv\Scripts\python scripts\serve.py produccion
```

API en http://localhost:8000.

| Ruta | Qué hace |
| --- | --- |
| `GET /health` | Dice si está encendida |
| `GET /environment` | Responde `pruebas` en el entorno de pruebas, y avisa si la IA es la simulada; en producción no existe |
| `POST /companies` | Crea una empresa; quien la crea queda como administrador. Cada persona puede crear hasta 5 |
| `GET /companies` | Lista las empresas del usuario |
| `POST /companies/{company_id}/documents` | Sube un archivo y lo procesa en segundo plano; con `folder_id`, queda en esa carpeta. Si ya hay uno con ese nombre responde 409 y no sube nada, salvo con `keep_both` o con `replaces`, que lo pone en lugar de ese documento cuando termina de leerse |
| `GET /companies/{company_id}/documents` | Lista los documentos que el usuario puede ver y su estado |
| `PATCH /companies/{company_id}/documents/{document_id}` | Mueve un documento a otra carpeta; solo quien lo subió o un administrador |
| `DELETE /companies/{company_id}/documents/{document_id}` | Borra un documento; solo quien lo subió o un administrador |
| `DELETE /companies/{company_id}/documents/{document_id}/replacement` | Descarta la versión nueva de un documento, si no se pudo leer |
| `POST /companies/{company_id}/documents/{document_id}/dates` | Vuelve a buscar sus vencimientos, si falló o si se subió antes de que se buscaran; solo quien lo subió o un administrador |
| `GET /companies/{company_id}/dates` | Lista los vencimientos de los documentos que el usuario puede ver, y cuáles le avisan hoy. Los que falta confirmar los ve solo quien puede confirmarlos |
| `PATCH /companies/{company_id}/dates/{date_id}` | Confirma, corrige o descarta un vencimiento; solo quien subió el documento o un administrador |
| `POST /companies/{company_id}/dates/seen` | Marca como vistos los avisos indicados, solo para ese usuario |
| `PUT /companies/{company_id}/notice-days` | Cambia con cuántos días de anticipación se avisa (administradores) |
| `GET /companies/{company_id}/folders` | Lista las carpetas que el usuario puede ver |
| `POST /companies/{company_id}/folders` | Crea una carpeta y define quiénes la ven (administradores) |
| `PUT /companies/{company_id}/folders/{folder_id}` | Cambia el nombre de una carpeta y quiénes la ven (administradores) |
| `DELETE /companies/{company_id}/folders/{folder_id}` | Borra una carpeta vacía (administradores) |
| `POST /companies/{company_id}/questions` | Responde con los documentos que el usuario puede ver y guarda el intercambio; con `conversation_id`, sigue ese chat, y con `document_ids`, usa solo esos documentos |
| `POST /companies/{company_id}/questions/stream` | Lo mismo, con el texto a medida que la IA lo escribe: un JSON por renglón, y en el último lo que se guardó o el error. Si se corta la conexión, igual se termina, se guarda y cuenta |
| `POST /companies/{company_id}/readings/stream` | Lee documentos enteros: con uno lo resume, y con dos los compara. Responde en vivo y lo guarda en el chat, como una pregunta. Si es demasiado largo responde 413 sin descontar, y se puede pedir de nuevo con `first_page` y `last_page` |
| `GET /companies/{company_id}/readings` | Dice cuántos documentos enteros le quedan a la empresa este mes |
| `GET /companies/{company_id}/conversations` | Lista los últimos 100 chats del usuario; nadie más los ve en la app |
| `POST /companies/{company_id}/conversations/search` | Busca un texto en los nombres, preguntas y respuestas de todos los chats del usuario, sin distinguir mayúsculas ni tildes |
| `GET /companies/{company_id}/conversations/{conversation_id}` | Devuelve las preguntas, respuestas y fuentes de un chat; si usó algo de una carpeta que ya no puede ver, de esa respuesta va solo la pregunta; `outdated` nombra los documentos que después se reemplazaron |
| `GET /companies/{company_id}/conversations/{conversation_id}/files/{exchange_id}` | Descarga el archivo que se armó en esa respuesta; `format` elige entre el pedido y PDF |
| `GET /companies/{company_id}/conversations/{conversation_id}/files/{exchange_id}/preview` | Devuelve el contenido de ese archivo, para verlo sin descargarlo |
| `PATCH /companies/{company_id}/conversations/{conversation_id}` | Le cambia el nombre a un chat |
| `DELETE /companies/{company_id}/conversations/{conversation_id}` | Borra un chat |
| `GET /companies/{company_id}/people` | Lista los miembros y, a los administradores, las invitaciones pendientes |
| `POST /companies/{company_id}/invitations` | Invita a un correo (administradores) |
| `DELETE /companies/{company_id}/invitations/{invitation_id}` | Cancela una invitación (administradores) |
| `PATCH /companies/{company_id}/members/{user_id}` | Le da o le saca el rol de administrador a alguien (administradores) |
| `DELETE /companies/{company_id}/members/{user_id}` | Quita a alguien de la empresa (administradores); cualquiera puede quitarse a sí mismo |
| `GET /companies/{company_id}/activity` | Muestra quién hizo qué, del más nuevo al más viejo y por páginas; se puede filtrar por persona y por tipo (administradores) |
| `GET /companies/{company_id}/activity/summary` | Dice desde cuándo hay registro y quiénes aparecen (administradores) |
| `GET /companies/{company_id}/usage` | Muestra lo usado en el mes y los límites (administradores) |
| `GET /companies/{company_id}/brand` | Muestra los datos, el color y la letra que llevan los Word y los PDF de la empresa (administradores) |
| `PUT /companies/{company_id}/brand` | Los guarda, con el logo si viene uno (administradores) |
| `GET /companies/{company_id}/brand/logo` | Descarga el logo guardado (administradores) |
| `POST /companies/{company_id}/brand/sample` | Arma un Word o un PDF de ejemplo con esos datos, sin guardarlos (administradores) |
| `GET /invitations` | Lista las invitaciones que recibió el usuario |
| `POST /invitations/{invitation_id}/accept` | Acepta una invitación y suma al usuario como miembro |
| `DELETE /invitations/{invitation_id}` | Rechaza una invitación |

Una empresa nunca se queda sin administrador: la base rechaza cualquier cambio que la deje así, también desde el panel de Supabase o al borrar una cuenta.

Las invitaciones no envían correos: la persona la ve al ingresar con ese mismo correo, ya confirmado.

Salvo las dos primeras, todas requieren `Authorization: Bearer <token de Supabase>`. Las que llevan `company_id`, además, que el usuario sea miembro de esa empresa.

Cada empresa tiene un plan con límites por mes de preguntas, archivos armados, documentos subidos y documentos leídos enteros. Los planes están en la tabla `plans`, y el de cada empresa, en `companies.plan_id`: se cambian desde Supabase. Al llegar a un límite, la API responde 429. Para ajustarlos con números reales, `ai_usage` anota cuántos tokens usó la IA en cada cosa, sin quién fue ni qué preguntó.

Al comparar, el programa busca primero las frases que están en un solo documento y se las pasa a la IA para que las explique. Lo que ella no explica se muestra igual, y una cita que no está en el documento no se muestra. Para medir cuánto encuentra con la IA de verdad, desde `backend/`: `python -m scripts.measure_readings`. Usa documentos inventados y la clave de prueba.

Al terminar de leer un documento, la IA propone los vencimientos que encuentra. Se guardan solo los que tienen una frase que está tal cual en el documento y de la que sale esa fecha: si hay que calcularla, la cuenta la hace el programa. Avisan recién cuando una persona los confirma, y dentro de la app: no se mandan correos. Los confirmados se pueden agregar a un calendario con un archivo `.ics`, que arma el navegador (`frontend/src/lib/calendar.ts`). Los días se cuentan en hora de Argentina. `python -m scripts.measure_dates` mide con la IA verdadera cuántos encuentra.

Los Word y los PDF llevan la imagen de la empresa del momento en que se bajan, también los que ya estaban armados. Sin nada configurado, salen como siempre; el Excel no cambia. Si el color elegido es muy claro, los títulos salen más oscuros para que se lean.

El procesamiento corre dentro del servidor: si se reinicia a mitad de camino, al volver a prender los documentos sin terminar quedan como "No se pudo leer", se devuelve su cupo y hay que volver a subirlos. Si en ese momento la base no responde, la API prende igual, lo anota en el registro y lo resuelve en el próximo arranque.

### Seguridad

- **Datos:** solo el backend lee y escribe en la base; con la clave pública de la web no se accede a ninguna tabla. Cada ruta revisa la sesión, la empresa y las carpetas.
- **Registro de actividad:** cada cambio y su anotación los hace una misma función de la base. La clave del backend solo puede leer el registro, y no puede hacer esos cambios por otro lado.
- **Archivos subidos:** se abren en un proceso aparte, con tope de memoria (1 GB) y de tiempo (90 segundos), porque un archivo chico puede estar armado para agotar el servidor. Ver `app/sandbox.py`. Del logo de la empresa se guarda una imagen nueva, y no el archivo que subieron; no se aceptan SVG, que pueden traer código.
- **Pedidos:** hay un tamaño máximo, y cada persona puede tener hasta 4 pedidos lentos a la vez. Ver `app/limits.py`.
- **Contraseñas:** al menos 8 caracteres, con letras y números. Lo piden la web y Supabase; lo de Supabase se configura en su panel (Authentication > Sign In / Providers > Email), no en este repositorio.
- **Límites de uso:** lo que falla por culpa del pedido cuenta igual, para que repetirlo no permita usar la IA sin límite.

Antes de publicarlo falta: HTTPS y un límite de pedidos por dirección IP delante de la API. El cupo de pedidos lentos se cuenta en memoria: vale para un solo proceso del servidor.

### Copias de seguridad

> ¿Se perdieron datos? Seguí [docs/restaurar.md](docs/restaurar.md), paso a paso.

`python -m scripts.backup`, desde `backend/`, copia la base y los archivos subidos a un depósito externo compatible con S3. **Todavía no copia los datos reales:** hoy se prueba únicamente con la base de pruebas.

- **Qué guarda:** toda la base (estructura, permisos, datos y usuarios, con sus contraseñas cifradas por Supabase) y cada archivo una sola vez, aunque esté en muchas copias.
- **Cifrado:** todo se cifra antes de salir, también los nombres. Sin la clave, las copias no se pueden abrir y nadie la puede recuperar.
- **Cuándo vale:** cada copia termina con un inventario, que es lo último que se guarda, después de volver a leer lo guardado. Sin inventario, la copia no vale. Si algo falla, el programa termina en error.
- **Qué muestra:** cuántas filas y archivos copió, y cuántos MB bajó de Supabase, que en el plan gratis da 5 GB por mes. Nunca nombres de documentos ni claves.
- **Cuánto se conserva:** la última copia de cada día, por 30 días, y la última de cada mes, por 12 meses. Al terminar cada una se borran las que sobran, y los archivos que ya no necesita ninguna. Lo guardado en los últimos 15 días no se borra nunca, así que conviene configurar el depósito para que bloquee el borrado durante 14: quien robe la clave no va a poder eliminarlo.
- **Qué necesita:** Docker, `npm ci` en la raíz y estas variables, que se describen en `backend/scripts/backup_tools.py`: `BACKUP_SOURCE_*` (qué Supabase copiar), `BACKUP_STORE_*` (el depósito) y `BACKUP_PASSWORD` (la clave de cifrado).

`python -m scripts.restore` devuelve una copia a un Supabase **vacío**: la última, o la de la fecha que se le diga. El destino va en las variables `RESTORE_*`, o en el archivo `backend/.env.restaurar`; con `--probar` no hacen falta, porque usa uno descartable en esta computadora y lo borra al terminar.

- **Antes de tocar nada** comprueba la copia entera: si la clave es otra, o si falta o cambió algo, avisa y no sigue.
- **Se niega** a restaurar sobre producción, y sobre cualquier base que ya tenga datos.
- **Al terminar** vuelve a leer todo y lo compara con la copia: filas, archivos y permisos. Un Supabase nuevo le abre las tablas a la clave pública, así que primero cierra eso.

Una copia nunca va al repositorio: un test falla si encuentra una.

Tres flujos de GitHub las hacen solas. Empiezan a funcionar cuando estén en `main` y con sus claves cargadas; hasta entonces no corren.

| Flujo | Cuándo | Qué hace |
| --- | --- | --- |
| Copia de seguridad | Todos los días, 3:37 | Hace la copia y borra las viejas |
| Control de las copias | Todos los días, 18:13 | Falla si la última tiene más de 36 horas, por si la copia ni siquiera arrancó |
| Prueba de restauración | El 2 de cada mes, 6:23 | Restaura la última en un Supabase descartable y la compara |

Si uno falla, GitHub manda un correo a quien subió el horario. También se pueden correr a mano, desde Actions. Las claves se cargan en GitHub con los mismos nombres que las variables, y ninguna le llega a un flujo que no la necesita: lo controla `backend/tests/test_workflow.py`.

### Tests del backend

Son dos grupos, y cada uno se corre con su comando, desde `backend/`:

```powershell
.\.venv\Scripts\python -m pytest                      # rápidos: no necesitan Docker ni la base
.\.venv\Scripts\python -m pytest tests/integracion    # de integración: contra la base de pruebas
```

- **Rápidos:** usan una imitación de la base en memoria. El primer comando corre solo estos.
- **De integración:** usan la base, el login y los archivos del entorno de pruebas; lo único simulado es la IA. Prueban lo que la imitación no puede: permisos, aislamiento entre empresas y pedidos simultáneos. Necesitan el entorno creado y prendido (ver [Entorno de pruebas](#entorno-de-pruebas)); si no, fallan y dicen qué hacer. Cada test crea sus propios datos y los borra al terminar. Tardan unos ocho minutos: uno de ellos restaura una copia entera en otro Supabase, que crea y borra.

Al agregar una ruta que recibe un identificador, hay que sumarla a la lista de `backend/tests/integracion/test_isolation.py`: hasta entonces, ese test falla.

### Frontend

Desde `frontend/`:

```powershell
Copy-Item .env.example .env.local
npm run dev
```

Web en http://localhost:3000. Necesita el backend encendido.

### Tests del frontend

También son dos grupos, y se corren desde `frontend/`:

```powershell
npx playwright install chromium   # una sola vez: el navegador de las pruebas
npm run e2e                       # de punta a punta, en el navegador
npm test                          # rápidos: los controles para no mezclar pruebas con producción
```

`npm run e2e` prende la API y la web de pruebas, con la IA simulada, y las apaga al terminar aunque algo falle. Necesita la base de pruebas prendida y los puertos 3010 y 8010 libres; si no, falla y dice qué hacer. Cada prueba crea sus propios datos y los borra. Tarda unos dos minutos.

Si algo falla, en `frontend/test-results/` quedan la última pantalla y el paso a paso, que se abre con `npx playwright show-trace` y la ruta del `trace.zip`.

### Pruebas en GitHub

En cada subida, GitHub corre todos los tests de arriba en una máquina suya, con su propia base de pruebas y la IA simulada. No usa ninguna clave. Una subida que solo cambia documentación (`.md`) no los corre.

**Ver si pasó:** entrá a [Actions](https://github.com/vernautn/rag-empresas/actions). Antes ingresá a GitHub con tu cuenta: el repositorio es privado y, sin sesión, ese enlace muestra "404". Arriba de todo está la última subida:

- **Tilde verde:** pasó todo.
- **Círculo amarillo:** todavía está corriendo.
- **Cruz roja:** algo falló.
- **Gris:** se cortó porque llegó otra subida después. Vale la más nueva.

**Si quedó en rojo**, lo subido está guardado, pero no lo pases a `main` ni a producción hasta que quede en verde:

1. Entrá a esa corrida y después a `pruebas`: el paso con la cruz es el que falló.
2. Si es "Instalar las librerías" o "Crear la base de pruebas", puede haber sido un corte de internet: probá una vez con **Re-run jobs**.
3. Si vuelve a fallar, o es otro paso, pasale a Claude el enlace de esa corrida y pedile que lo arregle.

Si falló en el navegador, al pie de la corrida queda `test-results` durante 3 días, con la última pantalla y el paso a paso.
