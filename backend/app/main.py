from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.companies import router as companies_router
from app.config import ServerSettings
from app.conversations import router as conversations_router
from app.documents import router as documents_router
from app.folders import router as folders_router
from app.limits import BodyLimit, SecurityHeaders
from app.people import router as people_router
from app.questions import router as questions_router
from app.usage import router as usage_router

# Sin la documentación automática, que le muestra a cualquiera todas las rutas.
app = FastAPI(title="RAG Empresas API", version="0.1.0", openapi_url=None)
app.add_middleware(BodyLimit)
app.add_middleware(SecurityHeaders)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[ServerSettings().frontend_origin],
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(companies_router)
app.include_router(conversations_router)
app.include_router(documents_router)
app.include_router(folders_router)
app.include_router(people_router)
app.include_router(questions_router)
app.include_router(usage_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
