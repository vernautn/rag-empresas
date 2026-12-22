from fastapi import FastAPI

from app.documents import router as documents_router

app = FastAPI(title="RAG Empresas API", version="0.1.0")
app.include_router(documents_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
