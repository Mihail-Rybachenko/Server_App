from html import escape
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse


ASSETS = Path(__file__).with_name("static")


def install_docs_ui(app: FastAPI) -> None:
    @app.get("/docs", include_in_schema=False, response_class=HTMLResponse)
    def docs(request: Request):
        root = escape(request.scope.get("root_path", "").rstrip("/"), quote=True)
        html = (ASSETS / "docs.html").read_text(encoding="utf-8")
        html = html.replace("__ROOT_PATH__", root).replace("__APP_TITLE__", escape(app.title))
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    @app.get("/docs-assets/{name}", include_in_schema=False)
    def asset(name: str):
        # An explicit allowlist also prevents access to server source files.
        if name not in {"docs.js", "docs.css"}:
            from starlette.exceptions import HTTPException
            raise HTTPException(404)
        return FileResponse(ASSETS / name, headers={"Cache-Control": "no-store"})
