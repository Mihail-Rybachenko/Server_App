from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from starlette.exceptions import HTTPException


ASSETS = Path(__file__).with_name("static")


def install_site(app: FastAPI) -> None:
    @app.get("/", include_in_schema=False)
    def site(request: Request):
        return FileResponse(ASSETS / "site.html", headers={"Cache-Control": "no-store"})

    @app.get("/assets/{name}", include_in_schema=False)
    def asset(name: str):
        if name not in {"session.js", "site.js", "site.css"}:
            raise HTTPException(404)
        return FileResponse(ASSETS / name, headers={"Cache-Control": "no-store"})
