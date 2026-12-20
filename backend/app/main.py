"""Точка входа FastAPI: health-check, Sentry, роутер v1."""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

import sentry_sdk
from fastapi import FastAPI
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.router import api_router
from app.core.config import settings
from app.services.payment_reminders import reminder_loop
from app.services.ycp import cabinet_path

BRAND_DIR = Path(__file__).resolve().parent / "static" / "brand"
FAVICON_SVG = "/favicon.svg"


# Хэшированные бандлы Vite (assets/*) неизменны — кэшируем надолго. Всё остальное, и главное
# index.html, клиент обязан перепроверять: без Cache-Control WebView Telegram кэширует
# страницу эвристически, и вернувшиеся клиенты неделями сидят на старой сборке мини-аппа.
_IMMUTABLE_CACHE = "public, max-age=31536000, immutable"
_REVALIDATE_CACHE = "no-cache"


class SPAStaticFiles(StaticFiles):
    """StaticFiles с SPA-fallback (на 404 отдаёт index.html) и явной политикой кэша."""

    async def get_response(self, path: str, scope):  # type: ignore[override]
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404:
                raise
            response = await super().get_response("index.html", scope)
            path = "index.html"
        if response.status_code in (200, 304):
            immutable = path.startswith("assets/")
            response.headers["Cache-Control"] = _IMMUTABLE_CACHE if immutable else _REVALIDATE_CACHE
        return response


if settings.sentry_dsn:
    sentry_sdk.init(dsn=settings.sentry_dsn, environment=settings.app_env, traces_sample_rate=0.1)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    task: asyncio.Task | None = None
    if settings.scheduler_enabled and settings.app_env != "ci":
        task = asyncio.create_task(reminder_loop())
    yield
    if task is not None:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="casetop API",
    version="0.1.0",
    description="Backend базового этапа: каталог, заказы, клиенты, оплата, доставка, webhooks.",
    docs_url=None,
    redoc_url=None,
    lifespan=lifespan,
)


class YcpCabinetPaths:
    """Кабинет YCP дописывает `/api/v1/...` к URL из настроек.

    Хендлеры зарегистрированы на `/api/v1/ycp/...`. Сюда же попадают
    `/ycp/api/v1/...`, корень `/api/v1/warehouses` и `//api/v1/...`
    (так кабинет склеивает адрес сайта без слэша и со слэшем).
    """

    def __init__(self, app):  # noqa: ANN001
        self.app = app

    async def __call__(self, scope, receive, send):  # noqa: ANN001
        if scope["type"] == "http":
            rewritten = cabinet_path(scope.get("path", ""))
            if rewritten is not None:
                scope = dict(scope)
                scope["path"] = rewritten
                scope["raw_path"] = rewritten.encode()
        await self.app(scope, receive, send)


app.add_middleware(YcpCabinetPaths)
app.include_router(api_router, prefix="/api/v1")


def _brand_file(name: str, media_type: str) -> FileResponse:
    return FileResponse(
        BRAND_DIR / name,
        media_type=media_type,
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/health", tags=["service"])
async def health() -> dict[str, str]:
    return {"status": "ok", "env": settings.app_env}


@app.get("/docs", include_in_schema=False)
async def swagger_ui() -> HTMLResponse:
    return get_swagger_ui_html(
        openapi_url=app.openapi_url or "/openapi.json",
        title=f"{app.title} — docs",
        swagger_favicon_url=FAVICON_SVG,
    )


@app.get("/redoc", include_in_schema=False)
async def redoc_ui() -> HTMLResponse:
    return get_redoc_html(
        openapi_url=app.openapi_url or "/openapi.json",
        title=f"{app.title} — docs",
        redoc_favicon_url=FAVICON_SVG,
    )


@app.get("/favicon.ico", include_in_schema=False)
async def favicon_ico() -> FileResponse:
    return _brand_file("favicon.ico", "image/x-icon")


@app.get("/favicon.svg", include_in_schema=False)
async def favicon_svg() -> FileResponse:
    return _brand_file("favicon.svg", "image/svg+xml")


@app.get("/apple-touch-icon.png", include_in_schema=False)
@app.get("/apple-touch-icon-precomposed.png", include_in_schema=False)
async def apple_touch_icon() -> FileResponse:
    return _brand_file("apple-touch-icon.png", "image/png")


# Загруженные медиа (фото каталога) — на /media, до корневого SPA-маршрута.
# Папку создаём при старте: том монтируется на запись (не :ro, как webroot).
os.makedirs(settings.media_root, exist_ok=True)
app.mount("/media", StaticFiles(directory=settings.media_root), name="media")

# Отдача собранных SPA с того же домена (после API-роутов, поэтому /api, /docs,
# /health имеют приоритет). Админка — на /admin (монтируется до корня), мини-
# приложение — на /. Более специфичный маршрут регистрируется первым.
if settings.webroot_admin and os.path.isdir(settings.webroot_admin):
    # /admin без слэша не матчится Mount'ом и иначе проваливается в корневой
    # SPA-маршрут мини-аппа (Starlette не редиректит bare-путь сам).
    @app.get("/admin", include_in_schema=False)
    async def admin_root_redirect() -> RedirectResponse:
        return RedirectResponse(url="/admin/")

    app.mount("/admin", SPAStaticFiles(directory=settings.webroot_admin, html=True), name="admin")

if settings.webroot and os.path.isdir(settings.webroot):
    app.mount("/", SPAStaticFiles(directory=settings.webroot, html=True), name="webapp")
