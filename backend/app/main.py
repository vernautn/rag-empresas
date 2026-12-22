from fastapi import FastAPI

from app.documents import router as documents_router
from app.questions import router as questions_router

app = FastAPI(title="RAG Empresas API", version="0.1.0")
app.include_router(documents_router)
app.include_router(questions_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
