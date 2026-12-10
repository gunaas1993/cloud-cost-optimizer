"""Serve the built dashboard, with a fallback for client-side routes (design section 11.4)."""

import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from app.errors import NotFound

logger = logging.getLogger("cco.static")

# Vite puts content-hashed files in assets/, so browsers may cache them for good.
IMMUTABLE = {"Cache-Control": "public, max-age=31536000, immutable"}
NO_CACHE = {"Cache-Control": "no-cache"}


def mount_dashboard(app: FastAPI, static_dir: Path) -> None:
    """Serve files from `static_dir`, and index.html for any other non-API GET path.

    Call this after every API router is included: the catch-all route must come last.
    """
    root = static_dir.resolve()
    index = root / "index.html"
    if not index.is_file():
        logger.info("No built dashboard, serving the API only", extra={"static_dir": str(root)})
        return

    @app.get("/{path:path}", include_in_schema=False)
    def dashboard(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise NotFound("No API endpoint matches this path.")
        candidate = (root / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(root):
            headers = IMMUTABLE if candidate.parent.name == "assets" else NO_CACHE
            return FileResponse(candidate, headers=headers)
        return FileResponse(index, headers=NO_CACHE)
