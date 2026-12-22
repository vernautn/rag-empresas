# RAG Empresas

Plataforma para que las empresas suban sus documentos (TXT, PDF, imágenes, etc.) y hagan preguntas sobre su contenido.

> Estado: el backend recibe TXT y PDF con texto (hasta 20 MB), extrae el contenido y lo divide en fragmentos. Faltan OCR, embeddings, consultas y la interfaz web.

## Stack

- **Backend:** Python + FastAPI (`backend/`)
- **Frontend:** TypeScript + Next.js (`frontend/`)
- **Base de datos, login y archivos:** Supabase (Postgres + pgvector). Migraciones en `supabase/migrations/`. El frontend todavía no está conectado.

## Desarrollo

Requiere Python 3.13+ y Node.js. Comandos para PowerShell, desde la raíz del repo.

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
Copy-Item .env.example .env   # completar SUPABASE_SECRET_KEY
.\.venv\Scripts\python -m fastapi dev app/main.py
```

API en http://localhost:8000 y documentación en http://localhost:8000/docs.

| Ruta | Qué hace |
| --- | --- |
| `POST /companies/{company_id}/documents` | Sube un archivo y lo procesa en segundo plano |
| `GET /companies/{company_id}/documents` | Lista los documentos y su estado |

Ambas requieren `Authorization: Bearer <token de Supabase>` de un miembro de la empresa.

El procesamiento corre dentro del servidor: si se reinicia a mitad de camino, ese documento queda sin terminar y hay que volver a subirlo.

Tests:

```powershell
.\.venv\Scripts\python -m pytest
```

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

Web en http://localhost:3000.
