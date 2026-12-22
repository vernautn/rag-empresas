# RAG Empresas

Plataforma para que las empresas suban sus documentos (TXT, PDF, imágenes, etc.) y hagan preguntas sobre su contenido.

> Estado: el backend recibe TXT, PDF, PNG, JPG y WEBP (hasta 20 MB), lee imágenes y páginas escaneadas con OCR (hasta 50 páginas escaneadas por PDF), y responde preguntas citando el documento y la página. Faltan registro de empresas y la interfaz web.

## Stack

- **Backend:** Python + FastAPI (`backend/`)
- **Frontend:** TypeScript + Next.js (`frontend/`)
- **Base de datos, login y archivos:** Supabase (Postgres + pgvector). Migraciones en `supabase/migrations/`. El frontend todavía no está conectado.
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
| `POST /companies/{company_id}/documents` | Sube un archivo y lo procesa en segundo plano |
| `GET /companies/{company_id}/documents` | Lista los documentos y su estado |
| `POST /companies/{company_id}/questions` | Responde una pregunta con los documentos de la empresa |

Todas requieren `Authorization: Bearer <token de Supabase>` de un miembro de la empresa.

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
