"""Start the lab server.

    python -m englishlab.run            HTTPS on 443 + setup page on 8080 (the lab)
    python -m englishlab.run --dev      plain HTTP on 127.0.0.1:8000 (development only)
"""
from __future__ import annotations

import argparse
import asyncio
import multiprocessing

import uvicorn

from . import certs, config
from .main import create_app, create_setup_app


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", action="store_true", help="HTTP on localhost only, for development")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--no-models", action="store_true", help="do not load speech models (UI work only)")
    a = ap.parse_args()
    app = create_app(load_models=not a.no_models)
    if a.dev:
        uvicorn.run(app, host="127.0.0.1", port=a.port or 8000, log_level="warning")
        return
    cfg = config.CFG
    ips = certs.make_server_cert()
    port = a.port or cfg.https_port
    p = "" if port == 443 else f":{port}"
    print("\n=== Spoken English for Madrasah server is running ===")
    for ip in ips:
        if ip != "127.0.0.1":
            print(f"  Students open:  https://{ip}{p}/        Setup page: http://{ip}:{cfg.http_port}/setup")
    print(f"  Also:           https://englishlab.local{p}/")
    print(f"  Data folder:    {cfg.data_root}")
    print("  Keep this window open (or run it as the Windows service).\n")
    https = uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=port, log_level="warning",
                                          ssl_certfile=str(cfg.data_root / "certs" / "server.crt"),
                                          ssl_keyfile=str(cfg.data_root / "certs" / "server.key")))
    http = uvicorn.Server(uvicorn.Config(create_setup_app(port), host="0.0.0.0", port=cfg.http_port,
                                         log_level="warning"))

    async def both():
        def quiet(lp, ctx):          # Chrome drops media connections mid-stream; harmless on Windows
            if not isinstance(ctx.get("exception"), (ConnectionResetError, ConnectionAbortedError)):
                lp.default_exception_handler(ctx)
        asyncio.get_running_loop().set_exception_handler(quiet)
        await asyncio.gather(https.serve(), http.serve())

    asyncio.run(both())


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
