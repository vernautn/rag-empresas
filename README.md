# RAG Empresas

Plataforma para que las empresas suban sus documentos (TXT, PDF, imágenes, etc.) y hagan preguntas sobre su contenido.

> Estado: funciona en local, con login, alta de empresa, subida de documentos y preguntas con sus fuentes. Recibe TXT, PDF, PNG, JPG y WEBP (hasta 20 MB), lee imágenes y páginas escaneadas con OCR (hasta 50 páginas escaneadas por PDF). Faltan invitar usuarios a una empresa, borrar documentos, recuperar la contraseña y publicarlo en internet.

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

API en http://localhost:8000 y documentación en http://localhost:8000/docs.

| Ruta | Qué hace |
| --- | --- |
| `POST /companies` | Crea una empresa; quien la crea queda como administrador |
| `GET /companies` | Lista las empresas del usuario |
| `POST /companies/{company_id}/documents` | Sube un archivo y lo procesa en segundo plano |
| `GET /companies/{company_id}/documents` | Lista los documentos y su estado |
| `POST /companies/{company_id}/questions` | Responde una pregunta con los documentos de la empresa |

Todas requieren `Authorization: Bearer <token de Supabase>`. Las que llevan `company_id`, además, que el usuario sea miembro de esa empresa.

El procesamiento corre dentro del servidor: si se reinicia a mitad de camino, ese documento queda sin terminar y hay que volver a subirlo.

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
