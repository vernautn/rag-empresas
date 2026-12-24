# RAG Empresas

Plataforma para que las empresas suban sus documentos (PDF, Word, Excel, PowerPoint, imágenes, etc.) y hagan preguntas sobre su contenido.

> Estado: funciona en local, con login, recuperación de contraseña, alta de empresa, invitaciones, subida y borrado de documentos y chats guardados que recuerdan lo anterior y muestran sus fuentes. Los documentos se pueden ordenar en carpetas, y las privadas las ven solo los administradores y las personas elegidas. Cada chat puede responder con todos los documentos o solo con algunos. También arma archivos de Word, Excel y PDF a pedido, leyendo los documentos completos (hasta unos 200 mil caracteres por archivo). Recibe PDF, Word (.docx), Excel (.xlsx), PowerPoint (.pptx), CSV, TXT, PNG, JPG y WEBP (hasta 20 MB), lee imágenes y páginas escaneadas con OCR (hasta 50 páginas escaneadas por PDF). Falta publicarlo en internet, que incluye configurar un servicio propio de correo: el de prueba de Supabase manda muy pocos mensajes por hora.

## Stack

- **Backend:** Python + FastAPI (`backend/`)
- **Frontend:** TypeScript + Next.js (`frontend/`)
- **Base de datos, login y archivos:** Supabase (Postgres + pgvector). Migraciones en `supabase/migrations/`.
- **IA (para pruebas):** Gemini, aislado en `backend/app/ai.py`. En el plan gratis, Google puede usar el contenido para mejorar sus productos: no subir documentos confidenciales.

## Desarrollo

Requiere Python 3.13+ y Node.js. Comandos para PowerShell, desde la raíz del repo.

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
Copy-Item .env.example .env   # completar las claves
.\.venv\Scripts\python -m fastapi dev app/main.py
```

API en http://localhost:8000.

| Ruta | Qué hace |
| --- | --- |
| `POST /companies` | Crea una empresa; quien la crea queda como administrador. Hasta 5 por persona |
| `GET /companies` | Lista las empresas del usuario |
| `POST /companies/{company_id}/documents` | Sube un archivo y lo procesa en segundo plano; con `folder_id`, queda en esa carpeta |
| `GET /companies/{company_id}/documents` | Lista los documentos que el usuario puede ver y su estado |
| `PATCH /companies/{company_id}/documents/{document_id}` | Mueve un documento a otra carpeta; solo quien lo subió o un administrador |
| `DELETE /companies/{company_id}/documents/{document_id}` | Borra un documento; solo quien lo subió o un administrador |
| `GET /companies/{company_id}/folders` | Lista las carpetas que el usuario puede ver |
| `POST /companies/{company_id}/folders` | Crea una carpeta y define quiénes la ven (administradores) |
| `PUT /companies/{company_id}/folders/{folder_id}` | Cambia el nombre de una carpeta y quiénes la ven (administradores) |
| `DELETE /companies/{company_id}/folders/{folder_id}` | Borra una carpeta vacía (administradores) |
| `POST /companies/{company_id}/questions` | Responde con los documentos que el usuario puede ver y guarda el intercambio; con `conversation_id`, sigue ese chat, y con `document_ids`, usa solo esos documentos |
| `GET /companies/{company_id}/conversations` | Lista los chats del usuario; nadie más los ve en la app |
| `GET /companies/{company_id}/conversations/{conversation_id}` | Devuelve las preguntas, respuestas y fuentes de un chat |
| `GET /companies/{company_id}/conversations/{conversation_id}/files/{exchange_id}` | Descarga el archivo que se armó en esa respuesta; `format` elige entre el pedido y PDF |
| `GET /companies/{company_id}/conversations/{conversation_id}/files/{exchange_id}/preview` | Devuelve el contenido de ese archivo, para verlo sin descargarlo |
| `DELETE /companies/{company_id}/conversations/{conversation_id}` | Borra un chat |
| `GET /companies/{company_id}/people` | Lista los miembros y, a los administradores, las invitaciones pendientes |
| `POST /companies/{company_id}/invitations` | Invita a un correo (administradores) |
| `DELETE /companies/{company_id}/invitations/{invitation_id}` | Cancela una invitación (administradores) |
| `DELETE /companies/{company_id}/members/{user_id}` | Quita a un miembro (administradores) |
| `GET /companies/{company_id}/usage` | Muestra lo usado en el mes y los límites (administradores) |
| `GET /invitations` | Lista las invitaciones que recibió el usuario |
| `POST /invitations/{invitation_id}/accept` | Acepta una invitación y suma al usuario como miembro |
| `DELETE /invitations/{invitation_id}` | Rechaza una invitación |

Las invitaciones no envían correos: la persona la ve al ingresar con ese mismo correo, ya confirmado.

Todas requieren `Authorization: Bearer <token de Supabase>`. Las que llevan `company_id`, además, que el usuario sea miembro de esa empresa.

Cada empresa tiene un plan con límites por mes de preguntas, archivos armados y documentos subidos. Los planes están en la tabla `plans`, y el de cada empresa, en `companies.plan_id`: se cambian desde Supabase. Al llegar a un límite, la API responde 429.

El procesamiento corre dentro del servidor: si se reinicia a mitad de camino, ese documento queda sin terminar y hay que volver a subirlo.

### Seguridad

- **Datos:** solo el backend lee y escribe en la base; con la clave pública de la web no se accede a ninguna tabla. Cada ruta revisa la sesión, la empresa y las carpetas.
- **Archivos subidos:** se abren en un proceso aparte, con tope de memoria (1 GB) y de tiempo (90 segundos), porque un archivo chico puede estar armado para agotar el servidor. Ver `app/sandbox.py`.
- **Pedidos:** hay un tamaño máximo, y cada persona puede tener hasta 4 pedidos lentos a la vez. Ver `app/limits.py`.
- **Contraseñas:** al menos 8 caracteres, con letras y números. Lo piden la web y Supabase; lo de Supabase se configura en su panel (Authentication > Sign In / Providers > Email), no en este repositorio.
- **Límites de uso:** lo que falla por culpa del pedido cuenta igual, para que repetirlo no permita usar la IA sin límite.

Antes de publicarlo falta: HTTPS y un límite de pedidos por dirección IP delante de la API. El cupo de pedidos lentos se cuenta en memoria: vale para un solo proceso del servidor.

Tests:

```powershell
.\.venv\Scripts\python -m pytest
```

### Frontend

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local
npm run dev
```

Web en http://localhost:3000. Necesita el backend encendido.
