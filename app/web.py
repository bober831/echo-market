import hashlib
import hmac
import json
import os
import time
from urllib.parse import parse_qsl
import asyncio

from aiohttp import web

from app.catalog import get_gift_attributes, get_gifts
from app.filters import validate_criteria


def validate_init_data(init_data: str, bot_token: str):
    if not init_data or not bot_token:
        return None
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = pairs.pop("hash")
        auth_date = int(pairs.get("auth_date", "0"))
        now = time.time()
        if now - auth_date > 86400 or auth_date > now + 60:
            return None
        data_check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
        calculated = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calculated, received_hash):
            return None
        user = json.loads(pairs["user"])
        return int(user["id"])
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None


@web.middleware
async def auth_middleware(request, handler):
    if request.path in ("/", "/health"):
        return await handler(request)
    token = os.getenv("BOT_TOKEN", "").strip()
    user_id = validate_init_data(request.headers.get("X-Telegram-Init-Data", ""), token)
    if not user_id:
        raise web.HTTPUnauthorized(text="Открой Mini App через Telegram.")
    request["user_id"] = user_id
    return await handler(request)


def _filter_id(request):
    raw = request.match_info.get("filter_id", "")
    try:
        value = int(raw)
        if value < 1:
            raise ValueError
        return value
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="Некорректный ID фильтра.")


async def _json_body(request):
    try:
        body = await request.json()
    except (json.JSONDecodeError, ValueError):
        raise web.HTTPBadRequest(text="Некорректный JSON.")
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="Ожидается JSON-объект.")
    return body


def create_web_app(store):
    app = web.Application(middlewares=[auth_middleware], client_max_size=64 * 1024)
    app["store"] = store

    async def index(request):
        return web.FileResponse("web/index.html")

    async def health(request):
        errors = await asyncio.to_thread(store.get_monitor_value, "consecutive_errors", "0")
        last = await asyncio.to_thread(store.get_monitor_value, "last_successful_poll", None)
        monitoring_ok = int(errors or 0) == 0 and last is not None
        return web.json_response({
            "ok": True,
            "monitoring_ok": monitoring_ok,
            "last_successful_poll": last,
            "consecutive_errors": int(errors or 0),
        })

    async def catalog(request):
        try:
            return web.json_response({"gifts": await get_gifts()})
        except Exception:
            raise web.HTTPServiceUnavailable(text="Не удалось загрузить каталог подарков. Попробуй позже.")

    async def catalog_attributes(request):
        try:
            data = await get_gift_attributes(request.match_info["gift"])
            return web.json_response(data)
        except ValueError as exc:
            raise web.HTTPNotFound(text=str(exc))
        except Exception:
            raise web.HTTPServiceUnavailable(text="Не удалось загрузить параметры подарка.")

    async def list_filters(request):
        rows = await asyncio.to_thread(store.list_filters, request["user_id"])
        return web.json_response([{
            "id": row["id"], "name": row["name"],
            "criteria": json.loads(row["criteria"]), "enabled": bool(row["enabled"])
        } for row in rows])

    async def create_filter(request):
        body = await _json_body(request)
        name = str(body.get("name") or "Мой фильтр").strip()[:60] or "Мой фильтр"
        criteria = body.get("criteria")
        try:
            validate_criteria(criteria)
        except (ValueError, TypeError) as exc:
            raise web.HTTPBadRequest(text=str(exc))
        try:
            fid = await asyncio.to_thread(store.add_filter, request["user_id"], name, criteria)
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc))
        return web.json_response(
            {"id": fid, "name": name, "criteria": criteria, "enabled": True}, status=201
        )

    async def update_filter(request):
        fid = _filter_id(request)
        body = await _json_body(request)
        name = str(body.get("name") or "Мой фильтр").strip()[:60] or "Мой фильтр"
        criteria = body.get("criteria")
        try:
            validate_criteria(criteria)
        except (ValueError, TypeError) as exc:
            raise web.HTTPBadRequest(text=str(exc))
        ok = await asyncio.to_thread(
            store.update_filter, request["user_id"], fid, name, criteria
        )
        if not ok:
            raise web.HTTPNotFound(text="Фильтр не найден.")
        return web.json_response({"ok": True})

    async def toggle_filter(request):
        fid = _filter_id(request)
        body = await _json_body(request)
        enabled = bool(body.get("enabled"))
        ok = await asyncio.to_thread(
            store.set_filter_enabled, request["user_id"], fid, enabled
        )
        if not ok:
            raise web.HTTPNotFound(text="Фильтр не найден.")
        return web.json_response({"ok": True, "enabled": enabled})

    async def delete_filter(request):
        fid = _filter_id(request)
        ok = await asyncio.to_thread(store.delete_filter, request["user_id"], fid)
        if not ok:
            raise web.HTTPNotFound(text="Фильтр не найден.")
        return web.json_response({"ok": True})

    app.router.add_get("/", index)
    app.router.add_get("/health", health)
    app.router.add_get("/api/catalog", catalog)
    app.router.add_get("/api/catalog/{gift}", catalog_attributes)
    app.router.add_get("/api/filters", list_filters)
    app.router.add_post("/api/filters", create_filter)
    app.router.add_put("/api/filters/{filter_id}", update_filter)
    app.router.add_patch("/api/filters/{filter_id}", toggle_filter)
    app.router.add_delete("/api/filters/{filter_id}", delete_filter)
    return app
