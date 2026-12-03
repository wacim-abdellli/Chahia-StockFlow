"""FastAPI application entrypoint for Chahia StockFlow."""

import logging
import re
import sys
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

_repo_root = Path(__file__).resolve().parents[2]
if (_repo_root / "sage_agent").is_dir() and str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.ocr.engine import get_ocr_engine

settings = get_settings()
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("stockflow.api")
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _background_warm_ocr() -> None:
    """Warm up local PaddleOCR models after startup without delaying server readiness."""
    try:
        engine = get_ocr_engine()
        ensure_fn = getattr(engine, "_ensure_loaded", None)
        if callable(ensure_fn):
            ensure_fn()
            logger.info("Local PaddleOCR models pre-warmed")
    except Exception as exc:
        logger.warning("PaddleOCR background pre-warm skipped: %s", exc)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Run startup safety validations and background OCR warm-up."""
    settings.assert_production_safe()
    if settings.app_env != "test":
        threading.Thread(target=_background_warm_ocr, daemon=True).start()
    yield


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    is_restricted_env = settings.app_env in {"staging", "production"}
    application = FastAPI(
        title=settings.app_name,
        version="0.2.0",
        lifespan=lifespan,
        docs_url=None if is_restricted_env else "/docs",
        redoc_url=None if is_restricted_env else "/redoc",
        openapi_url=None if is_restricted_env else "/openapi.json",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
        expose_headers=["X-Request-ID", "X-Total-Count"],
    )

    @application.middleware("http")
    async def request_logging_middleware(request: Request, call_next):
        raw_req_id = request.headers.get("x-request-id", "")
        request_id = raw_req_id if _VALID_REQUEST_ID.match(raw_req_id) else str(uuid.uuid4())
        request.state.request_id = request_id
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(self)"
        logger.info(
            "%s %s -> %s (%dms) req=%s",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
            request_id,
        )
        return response

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        req_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        logger.exception("Unhandled error on %s req=%s", request.url.path, req_id, exc_info=exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "request_id": req_id},
        )

    application.include_router(api_router, prefix=settings.api_v1_prefix)
    return application


app = create_app()
