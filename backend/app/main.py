"""
Application FastAPI principale.
"""
import asyncio
import os
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware  # gardé pour compatibilité
from app.api import router
from app.api_adherent import router as adherent_router
from app.api_partners import router as partners_router, uploads_router as partner_uploads_router
from app.database import init_db
from app.services.seed import seed_base_standard, ensure_adherent_2026_contract

# Charger le profil d'environnement depuis backend/
# - dev: .env.dev (isole les tests locaux de la prod)
# - prod: .env.prod puis .env (compat historique)
_backend_dir = Path(__file__).parent.parent
_profile = os.environ.get("RFA_ENV")
if not _profile:
    _profile = "prod" if os.environ.get("RAILWAY_ENVIRONMENT") else "dev"
if _profile == "prod":
    load_dotenv(_backend_dir / ".env.prod", override=False)
    load_dotenv(_backend_dir / ".env", override=False)
else:
    load_dotenv(_backend_dir / ".env.dev", override=False)

app = FastAPI(title="RFA Excel Import API", version="0.2.0")


async def _enterprise_watch_loop() -> None:
    """Veille quotidienne, activée en production Railway sauf désactivation explicite."""
    await asyncio.sleep(120)
    while True:
        try:
            from app.services.enterprise_watch import sync_all
            result = await asyncio.to_thread(sync_all)
            print(f"[ENTERPRISE WATCH] {result}")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[ENTERPRISE WATCH] warning: {exc}")
        await asyncio.sleep(24 * 60 * 60)


@app.exception_handler(Exception)
async def generic_exception_handler(request, exc):
    """Retourne le message d'erreur réel (500) ou préserve HTTPException (401, 403, etc.)."""
    from fastapi.responses import JSONResponse
    from fastapi import HTTPException
    if isinstance(exc, HTTPException):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    import traceback
    traceback.print_exc()
    detail = str(exc) if str(exc) else "Internal server error"
    return JSONResponse(status_code=500, content={"detail": detail})


# Initialiser la base de données au démarrage
@app.on_event("startup")
async def on_startup():
    try:
        init_db()
    except Exception as e:
        print(f"[STARTUP] init_db warning: {e}")
    try:
        seed_base_standard()
    except Exception as e:
        print(f"[STARTUP] seed warning: {e}")
    try:
        ensure_adherent_2026_contract()
    except Exception as e:
        print(f"[STARTUP] adherent 2026 seed warning: {e}")
    enabled_default = "1" if os.environ.get("RAILWAY_ENVIRONMENT") else "0"
    if os.environ.get("ENTERPRISE_WATCH_ENABLED", enabled_default).lower() in ("1", "true", "yes", "on"):
        app.state.enterprise_watch_task = asyncio.create_task(_enterprise_watch_loop())
    try:
        from app.services.notes_clients_sheet_copy import notes_sheet_copy_loop, schedule_enabled
        if schedule_enabled():
            app.state.notes_sheet_copy_task = asyncio.create_task(notes_sheet_copy_loop())
    except Exception as exc:
        print(f"[STARTUP] notes sheet copy warning: {exc}")


async def _cancel_background_task(name: str) -> None:
    task = getattr(app.state, name, None)
    if not task:
        return
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


@app.on_event("shutdown")
async def on_shutdown():
    await _cancel_background_task("enterprise_watch_task")
    await _cancel_background_task("notes_sheet_copy_task")

# CORS pour le frontend
_extra_origins = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()]

# Origines statiques toujours autorisées
_static_origins = [
    "http://localhost:5173",
    "http://localhost:3000",
    "http://localhost",
    "tauri://localhost",
    "https://tauri.localhost",
    "https://project-rfa-2.vercel.app",
    *_extra_origins,
]

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request as StarletteRequest
from starlette.responses import Response as StarletteResponse
from fastapi import HTTPException
import json

def _add_cors_headers(response: StarletteResponse, origin: str, allowed: bool) -> None:
    if allowed and origin:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Methods"] = "*"
        response.headers["Access-Control-Allow-Headers"] = "*"


class DynamicCORSMiddleware(BaseHTTPMiddleware):
    """Accepte les origines statiques + tous les sous-domaines *.vercel.app.
    Ajoute toujours les en-têtes CORS sur la réponse (y compris en cas d'erreur 500)
    pour que le frontend reçoive une réponse valide et affiche l'erreur."""
    async def dispatch(self, request: StarletteRequest, call_next):
        origin = request.headers.get("origin", "")
        allowed = (
            origin in _static_origins
            or origin.endswith(".vercel.app")
            or origin.startswith("http://localhost")
            or "tauri" in origin.lower()
        )
        if request.method == "OPTIONS":
            response = StarletteResponse(status_code=200)
            _add_cors_headers(response, origin, allowed)
            return response
        try:
            response = await call_next(request)
        except HTTPException as he:
            body = json.dumps({"detail": he.detail}).encode()
            response = StarletteResponse(
                content=body,
                status_code=he.status_code,
                media_type="application/json",
            )
        except Exception as e:
            import traceback
            traceback.print_exc()
            detail = str(e) if str(e) else "Internal server error"
            body = json.dumps({"detail": detail}).encode()
            response = StarletteResponse(
                content=body,
                status_code=500,
                media_type="application/json",
            )
        _add_cors_headers(response, origin, allowed)
        return response

app.add_middleware(DynamicCORSMiddleware)

app.include_router(router, prefix="/api", tags=["api"])
app.include_router(adherent_router, prefix="/api", tags=["adherent"])
app.include_router(partners_router, prefix="/api")
app.include_router(partner_uploads_router, prefix="/api")


@app.get("/")
async def root():
    return {"message": "RFA Excel Import API", "version": "0.1.0"}


@app.get("/health")
async def health():
    return {"status": "ok"}



