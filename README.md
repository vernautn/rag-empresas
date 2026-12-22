# RAG Empresas

Plataforma para que las empresas suban sus documentos (TXT, PDF, imágenes, etc.) y hagan preguntas sobre su contenido.

> Estado: estructura inicial. La subida de documentos y las consultas todavía no están implementadas.

## Stack

- **Backend:** Python + FastAPI (`backend/`)
- **Frontend:** TypeScript + Next.js (`frontend/`)
- **Base de datos, login y archivos:** Supabase (Postgres + pgvector). Migraciones en `supabase/migrations/`. El backend y el frontend todavía no están conectados.

## Desarrollo

Requiere Python 3.13+ y Node.js. Comandos para PowerShell, desde la raíz del repo.

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m fastapi dev app/main.py
```

API en http://localhost:8000 y documentación en http://localhost:8000/docs.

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
