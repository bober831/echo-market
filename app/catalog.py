import asyncio
import os
import time
from urllib.parse import quote

import httpx

API_BASE = os.getenv("GIFTS_CATALOG_API", "https://api.changes.tg").rstrip("/")
CACHE_SECONDS = int(os.getenv("GIFTS_CATALOG_CACHE_SECONDS", "21600"))
_catalog_cache = {"expires": 0, "items": None}
_detail_cache = {}


def _as_entries(payload):
    if isinstance(payload, dict):
        for key in ("gifts", "items", "results"):
            if isinstance(payload.get(key), list):
                payload = payload[key]
                break
        else:
            entries = []
            for key, value in payload.items():
                if isinstance(value, str):
                    entries.append({"id": str(key), "name": value})
                elif isinstance(value, dict):
                    entries.append({"id": str(value.get("id") or key), **value})
            return entries
    if not isinstance(payload, list):
        return []
    return payload


def _gift_name(value):
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        return str(value.get("name") or value.get("title") or value.get("gift") or "").strip()
    return ""


async def _get_json(client, path):
    response = await client.get(f"{API_BASE}/{path.lstrip('/')}")
    response.raise_for_status()
    return response.json()


async def get_gifts():
    now = time.monotonic()
    if _catalog_cache["items"] is not None and now < _catalog_cache["expires"]:
        return _catalog_cache["items"]

    timeout = httpx.Timeout(15.0, connect=8.0)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        ids_payload = await _get_json(client, "ids")
        try:
            upgradable_payload = await _get_json(client, "gifts")
        except (httpx.HTTPError, ValueError):
            upgradable_payload = []

    upgradable = {_gift_name(x).casefold() for x in _as_entries(upgradable_payload)}
    result = []
    seen = set()
    for raw in _as_entries(ids_payload):
        name = _gift_name(raw)
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        gift_id = raw.get("id") if isinstance(raw, dict) else None
        result.append({
            "id": str(gift_id or ""),
            "name": name,
            "collectible": name.casefold() in upgradable,
        })
    result.sort(key=lambda x: x["name"].casefold())
    if not result:
        raise RuntimeError("Каталог подарков вернул пустой список.")
    _catalog_cache.update(items=result, expires=now + CACHE_SECONDS)
    return result


def _attribute_names(payload, key):
    if isinstance(payload, dict):
        for candidate in (key, "items", "results"):
            if isinstance(payload.get(candidate), list):
                payload = payload[candidate]
                break
    if not isinstance(payload, list):
        return []
    names = []
    seen = set()
    for item in payload:
        name = _gift_name(item)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            names.append(name)
    return sorted(names, key=str.casefold)


async def get_gift_attributes(gift_name):
    catalog = await get_gifts()
    known = {item["name"].casefold(): item["name"] for item in catalog}
    canonical = known.get(gift_name.casefold())
    if not canonical:
        raise ValueError("Подарок отсутствует в каталоге.")
    cache_key = canonical.casefold()
    cached = _detail_cache.get(cache_key)
    now = time.monotonic()
    if cached and now < cached["expires"]:
        return cached["data"]

    encoded = quote(canonical, safe="")
    timeout = httpx.Timeout(15.0, connect=8.0)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        paths = (f"models/{encoded}", f"backdrops/{encoded}", f"symbols/{encoded}")
        responses = await asyncio.gather(
            *(_get_json(client, path) for path in paths),
            return_exceptions=True,
        )
    data = {
        "models": _attribute_names(responses[0], "models") if not isinstance(responses[0], Exception) else [],
        "backdrops": _attribute_names(responses[1], "backdrops") if not isinstance(responses[1], Exception) else [],
        "symbols": _attribute_names(responses[2], "symbols") if not isinstance(responses[2], Exception) else [],
    }
    _detail_cache[cache_key] = {"data": data, "expires": now + CACHE_SECONDS}
    return data
