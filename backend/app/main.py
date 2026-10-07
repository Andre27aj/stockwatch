import logging
import time
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api import routes, ws
from .config import get_settings
from .core import Core

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("yfinance").setLevel(logging.CRITICAL)


@asynccontextmanager
async def lifespan(app: FastAPI):
    core = Core(get_settings())
    app.state.core = core
    await core.start()
    try:
        yield
    finally:
        await core.stop()


app = FastAPI(title="StockWatch", lifespan=lifespan)
settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(routes.router)
app.include_router(ws.router)


VERSION_FILE = Path(__file__).with_name("VERSION")
STARTED_AT = time.time()


@app.get("/healthz")
def healthz() -> dict:
    # version = identifiant du paquet déployé ; started_at = démarrage du processus (vérifie un redémarrage).
    version = VERSION_FILE.read_text().strip() if VERSION_FILE.exists() else "dev"
    return {"ok": True, "version": version, "started_at": STARTED_AT}


# Front compilé servi par le backend (optionnel : sinon, Cloudflare Pages).
dist = settings.frontend_dist
if dist.is_dir() and (dist / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path == "api" or path.startswith(("api/", "ws")):
            raise HTTPException(404, "Introuvable.")
        f = (dist / path).resolve()
        if path and f.is_file() and dist.resolve() in f.parents:
            return FileResponse(f)
        return FileResponse(dist / "index.html")
