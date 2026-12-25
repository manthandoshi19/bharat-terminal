from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.routes.alerts import router as alerts_router
from app.api.routes.assistant import router as assistant_router
from app.api.routes.auth import router as auth_router
from app.api.routes.companies import router as companies_router
from app.api.routes.market import router as market_router
from app.api.routes.news import router as news_router
from app.api.routes.screener import router as screener_router
from app.api.routes.watchlists import router as watchlists_router
from app.api.validation import safe_validation_error
from app.core.config import Settings, settings


class ApiCors:
    """Only authentication endpoints accept credentialed browser requests."""
    def __init__(self, app, origins):
        options = dict(
            allow_origins=origins,
            expose_headers=["WWW-Authenticate", "Retry-After"],
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "X-CSRF", "X-Session-ID"],
        )
        self.public = CORSMiddleware(app, **options)
        self.auth = CORSMiddleware(app, allow_credentials=True, **options)

    async def __call__(self, scope, receive, send):
        middleware = self.auth if scope.get("path", "").startswith("/api/auth/") else self.public
        await middleware(scope, receive, send)


def create_app(config: Settings) -> FastAPI:
    app = FastAPI(
        title=config.app_name,
        docs_url="/docs" if config.is_development else None,
        redoc_url="/redoc" if config.is_development else None,
        openapi_url="/openapi.json" if config.is_development else None,
    )
    app.add_exception_handler(RequestValidationError, safe_validation_error)

    app.state.config = config
    app.add_middleware(ApiCors, origins=config.allowed_origins_list)

    app.include_router(health_router, prefix="/api")
    app.include_router(auth_router, prefix="/api")
    app.include_router(market_router, prefix="/api")
    app.include_router(screener_router, prefix="/api")
    app.include_router(companies_router, prefix="/api")
    app.include_router(watchlists_router, prefix="/api")
    app.include_router(alerts_router, prefix="/api")
    app.include_router(news_router, prefix="/api")
    app.include_router(assistant_router, prefix="/api")
    return app


app = create_app(settings)
