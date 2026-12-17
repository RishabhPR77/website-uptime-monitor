"""Entrypoint for Uvicorn and the standalone dashboard and worker."""

import logging
import os
from pathlib import Path


def create_app():
    os.environ.setdefault("EMBEDDED_WORKER", "true")
    if Path("web/index.html").is_file():
        os.environ.setdefault("FRONTEND_DIST", "web")

    from alembic import command
    from alembic.config import Config

    from uptimeguard.config import settings

    logging.getLogger("uvicorn.access").disabled = True
    _ = settings.cipher
    if settings.data_dir:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
    command.upgrade(Config("alembic.ini"), "head")

    from uptimeguard.bootstrap import provision
    from uptimeguard.main import app

    provision()
    return app


app = create_app()


def main():
    import uvicorn

    from uptimeguard.config import settings

    platform_port = os.getenv("PORT")
    uvicorn.run(
        app,
        host=os.getenv("HOST", "0.0.0.0" if platform_port else "127.0.0.1"),
        port=int(platform_port or 8000),
        access_log=False,
        timeout_graceful_shutdown=40,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    main()
