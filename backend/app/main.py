from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.activity import router as activity_router
from app.companies import router as companies_router
from app.company_brand import router as brand_router
from app.config import app_env, get_settings
from app.conversations import router as conversations_router
from app.dates import router as dates_router
from app.demo import forget_visitors
from app.documents import fail_interrupted
from app.documents import router as documents_router
from app.folders import router as folders_router
from app.limits import BodyLimit, RateLimit, SecurityHeaders
from app.people import router as people_router
from app.questions import router as questions_router
from app.readings import TooLong
from app.readings import router as readings_router
from app.usage import router as usage_router

# Al arrancar, y no en el primer pedido: con las claves mal puestas, el servidor no prende.
settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # Antes de recibir pedidos: lo que está sin terminar es de antes, y no algo recién subido.
    fail_interrupted()
    forget_visitors()
    yield


# Sin la documentación automática, que le muestra a cualquiera todas las rutas.
app = FastAPI(title="RAG Empresas API", version="0.1.0", openapi_url=None, lifespan=lifespan)
app.add_middleware(BodyLimit)
if settings.client_ip_header:  # En esta computadora, todos los pedidos son de la misma persona.
    app.add_middleware(RateLimit)
app.add_middleware(SecurityHeaders)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(activity_router)
app.include_router(companies_router)
app.include_router(conversations_router)
app.include_router(documents_router)
app.include_router(dates_router)
app.include_router(brand_router)
app.include_router(folders_router)
app.include_router(people_router)
app.include_router(questions_router)
app.include_router(readings_router)
app.include_router(usage_router)


@app.exception_handler(TooLong)
def too_long(_request: Request, error: TooLong) -> JSONResponse:
    content = {"detail": error.detail, "too_long": error.reading.model_dump(mode="json")}
    return JSONResponse(content, error.status_code)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


if app_env() == "pruebas":

    @app.get("/environment")
    def environment() -> dict[str, str | bool]:
        """Para comprobar, antes de probar algo, que no es la app verdadera."""
        return {"environment": "pruebas"} | ({"simulated_ai": True} if settings.simulated_ai else {})
