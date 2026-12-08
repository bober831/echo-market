import hashlib
import hmac
import json
import os
import time
from urllib.parse import parse_qsl

from aiohttp import web

from app.catalog import get_gift_attributes, get_gifts


def validate_init_data(init_data: str, bot_token: str):
    if not init_data or not bot_token:
        return None
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = pairs.pop("hash")
        auth_date = int(pairs.get("auth_date", "0"))
        if time.time() - auth_date > 86400 or auth_date > time.time() + 60:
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
    init_data = request.headers.get("X-Telegram-Init-Data", "")
    user_id = validate_init_data(init_data, token)
    if not user_id:
        raise web.HTTPUnauthorized(text="Open this Mini App from Telegram.")
    request["user_id"] = user_id
    return await handler(request)


def create_web_app(store):
    app = web.Application(middlewares=[auth_middleware], client_max_size=64 * 1024)
    app["store"] = store

    async def index(request):
        return web.FileResponse("web/index.html")

    async def health(request):
        return web.json_response({"ok": True})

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
        rows = store.list_filters(request["user_id"])
        return web.json_response([{
            "id": row["id"], "name": row["name"],
            "criteria": json.loads(row["criteria"]), "enabled": bool(row["enabled"])
        } for row in rows])

    async def create_filter(request):
        try:
            body = await request.json()
            name = str(body.get("name") or "Мой фильтр").strip()[:60]
            criteria = body.get("criteria")
            if not isinstance(criteria, dict) or not criteria:
                raise ValueError("Добавь хотя бы одно условие.")
            if len(json.dumps(criteria, ensure_ascii=False)) > 12000:
                raise ValueError("Слишком много условий.")
            fid = store.add_filter(request["user_id"], name, criteria)
            return web.json_response({"id": fid, "name": name, "criteria": criteria, "enabled": True}, status=201)
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            raise web.HTTPBadRequest(text=str(exc))

    async def update_filter(request):
        fid = int(request.match_info["filter_id"])
        try:
            body = await request.json()
            name = str(body.get("name") or "Мой фильтр").strip()[:60]
            criteria = body.get("criteria")
            if not isinstance(criteria, dict) or not criteria:
                raise ValueError("Добавь хотя бы одно условие.")
            if len(json.dumps(criteria, ensure_ascii=False)) > 12000:
                raise ValueError("Слишком много условий.")
            if not store.update_filter(request["user_id"], fid, name, criteria):
                raise web.HTTPNotFound(text="Фильтр не найден.")
            return web.json_response({"ok": True})
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            raise web.HTTPBadRequest(text=str(exc))

    async def toggle_filter(request):
        fid = int(request.match_info["filter_id"])
        body = await request.json()
        enabled = bool(body.get("enabled"))
        if not store.set_filter_enabled(request["user_id"], fid, enabled):
            raise web.HTTPNotFound(text="Фильтр не найден.")
        return web.json_response({"ok": True, "enabled": enabled})

    async def delete_filter(request):
        fid = int(request.match_info["filter_id"])
        if not store.delete_filter(request["user_id"], fid):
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
