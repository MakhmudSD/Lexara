import os
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes.visitor_activity import router as visitor_activity_router
from app.routes.demo_engagement import router as demo_engagement_router
from app.routes.admin import router as admin_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.limiter import limiter
from app.core.middleware import RequestContextMiddleware
from app.core.runtime import AppRuntime
from app.db.migrate import run_migrations
from app.routes import auth_router, chat_router, documents_router, health_router, workspaces_router
from app.routes.billing import router as billing_router, webhook_router
from app.routes.law_sync import router as law_sync_router
from app.routes.legal import router as legal_router
from app.routes.export import router as export_router
from app.routes.research import router as research_router
from app.routes.support import router as support_router, admin_router as support_admin_router
from app.routes.workspaces import org_workspace_router

logger = logging.getLogger(__name__)
ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://localhost:3000",
    "https://lexara-top.vercel.app",
    "https://lexara-mvp.vercel.app",
    "http://127.0.0.1:5173",
]


def create_app() -> FastAPI:
    settings = get_settings()
    runtime = AppRuntime.create(settings=settings)

    app = FastAPI(
        title="RAG SaaS API",
        version="2.0.0",
        description="Production-ready FastAPI backend for document Q&A.",
    )
    app.state.runtime = runtime
    app.state.settings = settings

    env_origins = [origin.strip() for origin in os.getenv("ALLOWED_ORIGINS", "").split(",") if origin.strip()]
    allowed_origins = list(dict.fromkeys([*ALLOWED_ORIGINS, *env_origins]))

    # Register rate-limiter state so @limiter.limit() decorators work
    app.state.limiter = limiter
    try:
        from slowapi.errors import RateLimitExceeded
        from slowapi import _rate_limit_exceeded_handler
        app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    except ImportError:
        pass

    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    register_exception_handlers(app)

    app.include_router(health_router)
    app.include_router(workspaces_router)
    app.include_router(org_workspace_router)
    app.include_router(documents_router)
    app.include_router(chat_router)
    app.include_router(admin_router)
    app.include_router(demo_engagement_router)
    app.include_router(visitor_activity_router)
    app.include_router(auth_router)
    app.include_router(billing_router)
    app.include_router(webhook_router)
    app.include_router(support_router)
    app.include_router(support_admin_router)
    app.include_router(law_sync_router)
    app.include_router(legal_router)
    app.include_router(research_router)
    app.include_router(export_router)

    @app.on_event("startup")
    def startup_event() -> None:
        try:
            logger.info("Starting RAG SaaS Backend...")
            logger.info("Running database migrations...")
            run_migrations()
            logger.info(
                "OpenAI key: %s | chat model: %s",
                "SET" if settings.openai_api_key else "NOT SET",
                settings.chat_model,
            )
            try:
                from app.services.embedding_service import _get_model
                _get_model()  # no-op for OpenAI path; validates import only
                logger.info("embedding_backend=openai model=%s", settings.embedding_model)
            except Exception as emb_exc:
                logger.warning("embedding_model_preload_failed: %s", emb_exc)
            logger.info("Backend initialized successfully")
        except Exception as exc:
            logger.error("Startup failed: %s", exc)
            raise

    @app.on_event("shutdown")
    def shutdown_event() -> None:
        logger.info("Shutting down backend...")

    return app


app = create_app()
