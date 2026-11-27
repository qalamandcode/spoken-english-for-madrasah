"""FastAPI application: API routers, the built frontend, fonts, and the HTTP setup page."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from . import auth, config, db, engine, lessons, recordings, seed, students
from . import activity, admin, feedback, imports, reports, video

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def create_app(load_models: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app):
        db.engine()
        seed.run()
        engine.start(load_models=load_models)
        reports.start_background()
        yield
        reports.stop_background()
        engine.stop()

    app = FastAPI(title="Spoken English for Madrasah", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    for r in (auth.router, students.router, lessons.router, recordings.router, feedback.router,
              activity.router, reports.router, video.router, admin.router, imports.router):
        app.include_router(r)

    @app.exception_handler(HTTPException)
    async def _http_err(_req, exc: HTTPException):
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code)

    @app.get("/api/health")
    def health():
        return {"ok": True, "speech_ready": engine.ready()}

    @app.get("/fonts/{name}")
    def font(name: str):
        p = (config.FONTS_DIR / name).resolve()
        if p.parent != config.FONTS_DIR.resolve() or not p.exists() or p.suffix.lower() not in (".ttf", ".woff2"):
            raise HTTPException(404, "Not found.")
        return FileResponse(p, media_type="font/ttf", headers={"Cache-Control": "public, max-age=31536000"})

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found.")
        static = config.STATIC_DIR
        f = (static / path).resolve()
        if path and f.is_file() and static.resolve() in f.parents:
            cache = "public, max-age=31536000, immutable" if "/assets/" in f.as_posix() else "no-cache"
            return FileResponse(f, headers={"Cache-Control": cache})
        index = static / "index.html"
        if not index.exists():
            return HTMLResponse("<h2>The app is not built yet.</h2><p>Run <code>npm run build</code> in app/web.</p>")
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app


def create_setup_app(https_port: int) -> FastAPI:
    """Plain-HTTP side (port 8080): only the client setup page and its two files.
    Everything else is redirected to HTTPS."""
    from . import certs
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/setup")
    def setup(request: Request):
        host = request.url.hostname
        port = "" if https_port == 443 else f":{https_port}"
        return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Student PC setup</title><style>body{{font-family:Segoe UI,Arial,sans-serif;background:#f6f5f1;color:#222;
padding:24px;max-width:720px;margin:auto;font-size:18px;line-height:1.5}}a{{color:#1a5d3a}}</style></head><body>
<h2>Set up this student PC (once)</h2><ol>
<li>Download both files into the same folder: <a href="/rootCA.cer">rootCA.cer</a> and
<a href="/client-setup.bat">client-setup.bat</a></li>
<li>Right-click <b>client-setup.bat</b> and choose <b>Run as administrator</b>.</li>
<li>Close every Chrome/Edge window.</li>
<li>Open <b>https://{host}{port}/</b> in Chrome or Edge.</li></ol></body></html>""")

    @app.get("/rootCA.cer")
    def root_ca():
        return FileResponse(config.CFG.data_root / "certs" / "rootCA.cer", filename="rootCA.cer",
                            media_type="application/pkix-cert")

    @app.get("/client-setup.bat")
    def client_setup():
        return FileResponse(config.APP_DIR / "deploy" / "client-setup.bat", filename="client-setup.bat",
                            media_type="application/octet-stream")

    @app.get("/{path:path}")
    def to_https(request: Request, path: str):
        port = "" if https_port == 443 else f":{https_port}"
        return RedirectResponse(f"https://{request.url.hostname}{port}/{path}")

    _ = certs
    return app
