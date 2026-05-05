from typing import Dict

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .db import REFS_DIR


app = FastAPI(title="Seedance refs-only file server")


@app.get("/")
def root() -> JSONResponse:
    return JSONResponse(
        {
            "ok": True,
            "message": "refs-only server; static files are available under /refs/{filename}",
        }
    )


@app.get("/health")
def health() -> Dict[str, bool]:
    return {"ok": True}


app.mount("/refs", StaticFiles(directory=str(REFS_DIR)), name="refs")
