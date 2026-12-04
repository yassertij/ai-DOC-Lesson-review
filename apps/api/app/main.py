from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    frontend_origin: str = "http://localhost:3000"
    deploy_profile: str = "A"
    env: str = "development"


settings = Settings()

# Swagger UI only in development (spec §8).
docs_url = "/api/v1/docs" if settings.env == "development" else None
app = FastAPI(title="DOCUAI API", version="0.0.1", docs_url=docs_url, redoc_url=None,
              openapi_url="/api/v1/openapi.json" if docs_url else None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/v1/health")
def health() -> dict:
    return {"status": "ok", "profile": settings.deploy_profile}
