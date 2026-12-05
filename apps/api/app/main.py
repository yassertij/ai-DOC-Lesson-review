from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import account, admin, ai, assistant, auth, documents, exercises, learning, revision
from app.core.config import settings

docs_url = "/api/v1/docs" if settings.env == "development" else None
app = FastAPI(title="DOCUAI API", version="0.1.0", docs_url=docs_url, redoc_url=None,
              openapi_url="/api/v1/openapi.json" if docs_url else None)
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_origin],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

PROBLEM = "application/problem+json"  # RFC 9457


def problem(status: int, title: str, **extra) -> JSONResponse:
    return JSONResponse({"type": "about:blank", "title": title, "status": status, **extra},
                        status_code=status, media_type=PROBLEM)


@app.exception_handler(HTTPException)
def http_problem(_: Request, e: HTTPException):
    return problem(e.status_code, str(e.detail))


@app.exception_handler(RequestValidationError)
def validation_problem(_: Request, e: RequestValidationError):
    # Only field locations and messages: never echo submitted values (passwords).
    errors = [{"loc": list(err["loc"]), "msg": err["msg"]} for err in e.errors()]
    return problem(422, "Validation error", errors=errors)


@app.middleware("http")
async def security(request: Request, call_next):
    # CSRF (spec §11.4): mutating requests must come from the frontend origin when Origin is sent.
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD", "OPTIONS") and origin and origin != settings.frontend_origin:
        return problem(403, "Bad origin")
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path != docs_url:  # Swagger UI needs its CDN scripts in development
        resp.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    if not settings.is_dev:
        resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return resp


app.include_router(auth.router, prefix="/api/v1")
app.include_router(account.router, prefix="/api/v1")
app.include_router(admin.router, prefix="/api/v1")
app.include_router(documents.router, prefix="/api/v1")
app.include_router(ai.router, prefix="/api/v1")
app.include_router(assistant.router, prefix="/api/v1")
app.include_router(learning.router, prefix="/api/v1")
app.include_router(exercises.router, prefix="/api/v1")
app.include_router(revision.router, prefix="/api/v1")


@app.get("/api/v1/health")
def health() -> dict:
    return {"status": "ok", "profile": settings.deploy_profile}
