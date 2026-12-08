import asyncio
import json
import logging
import os
import time

from telegram.error import BadRequest, Forbidden, NetworkError, RetryAfter, TimedOut
from app.filters import matches
from app.sources import JsonFeedSource

log = logging.getLogger(__name__)


def format_item(item, filter_names=None):
    title = str(item.get("name") or item.get("title") or "Найден новый подарок")
    lines = ["🎁 " + title]
    labels = {
        "collection": "Подарок",
        "model": "Модель",
        "backdrop": "Фон",
        "symbol": "Узор",
        "price": "Цена",
        "currency": "Валюта",
    }
    for key, label in labels.items():
        if item.get(key) is not None:
            lines.append(f"{label}: {item[key]}")
    if item.get("url"):
        lines.append("Открыть лот: " + str(item["url"]))
    lines.append("Источник: " + str(item.get("_source", "настроенная лента")))
    if filter_names:
        lines.append("Совпавшие фильтры: " + ", ".join(filter_names))
    return "\n".join(lines)


class SendLimiter:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.global_next = 0.0
        self.chat_next = {}

    async def wait(self, chat_id):
        async with self.lock:
            now = time.monotonic()
            target = max(self.global_next, self.chat_next.get(chat_id, 0.0))
            if target > now:
                await asyncio.sleep(target - now)
            sent_at = time.monotonic()
            self.global_next = sent_at + 1 / 25
            self.chat_next[chat_id] = sent_at + 1.0


async def _send_one(bot, store, limiter, chat_id, text):
    while True:
        await limiter.wait(chat_id)
        try:
            await bot.send_message(
                chat_id=chat_id,
                text=text,
                disable_web_page_preview=True,
            )
            return True
        except RetryAfter as exc:
            delay = getattr(exc, "retry_after", 1)
            if hasattr(delay, "total_seconds"):
                delay = delay.total_seconds()
            await asyncio.sleep(max(1, float(delay)))
        except Forbidden:
            await asyncio.to_thread(store.disable_user_filters, chat_id)
            log.info("Disabled filters for blocked or unavailable chat %s", chat_id)
            return False
        except BadRequest as exc:
            if "chat not found" in str(exc).casefold():
                await asyncio.to_thread(store.disable_user_filters, chat_id)
                log.info("Disabled filters for missing chat %s", chat_id)
            else:
                log.warning("Telegram rejected notification for %s: %s", chat_id, exc)
            return False
        except (TimedOut, NetworkError):
            await asyncio.sleep(2)
        except Exception:
            log.exception("Notification delivery failed for chat %s", chat_id)
            return False


async def monitor_loop(application, store):
    source = JsonFeedSource()
    limiter = SendLimiter()
    interval = max(15, int(os.getenv("POLL_INTERVAL_SECONDS", "60")))
    retention_days = max(1, int(os.getenv("RETENTION_DAYS", "30")))
    last_cleanup = 0.0

    consecutive_errors = 0
    while True:
        delay = interval
        try:
            items = await source.fetch()
            if not source.last_successful_sources:
                raise RuntimeError("Нет доступных источников: проверь FEED_URLS и ответы JSON-лент.")
            filters = await asyncio.to_thread(store.all_enabled_filters)
            by_source = {}
            for item in items:
                source_key = item.get("_source_key") or item.get("_source") or "unknown"
                by_source.setdefault(source_key, []).append(item)

            initialized_now = set()
            for source_key in source.last_successful_sources:
                initialized = await asyncio.to_thread(store.source_initialized, source_key)
                if not initialized:
                    for item in by_source.get(source_key, []):
                        key = item.get("_key")
                        if key:
                            await asyncio.to_thread(store.remember_item, key, item)
                            await asyncio.to_thread(store.record_price, key, item)
                    await asyncio.to_thread(store.mark_source_initialized, source_key)
                    initialized_now.add(source_key)
                    log.info("Source %s initialized; existing listings saved without notifications", source_key)

            for item in items:
                key = item.get("_key")
                if not key or (item.get("_source_key") or item.get("_source")) in initialized_now:
                    continue
                is_new = await asyncio.to_thread(store.remember_item, key, item)
                await asyncio.to_thread(store.record_price, key, item)
                if not is_new:
                    continue

                matches_by_user = {}
                for row in filters:
                    try:
                        criteria = json.loads(row["criteria"])
                        if matches(item, criteria):
                            matches_by_user.setdefault(row["user_id"], []).append(row["name"])
                    except (ValueError, TypeError, json.JSONDecodeError):
                        log.exception("Invalid filter %s", row["id"])

                message_by_user = {
                    uid: format_item(item, names)
                    for uid, names in matches_by_user.items()
                }
                for uid, message in message_by_user.items():
                    await _send_one(application.bot, store, limiter, uid, message)

            now = time.monotonic()
            if now - last_cleanup >= 3600:
                await asyncio.to_thread(store.cleanup_old_data, retention_days)
                last_cleanup = now
            await asyncio.to_thread(store.set_monitor_value, "last_successful_poll", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
            await asyncio.to_thread(store.set_monitor_value, "last_item_count", len(items))
            await asyncio.to_thread(store.set_monitor_value, "consecutive_errors", 0)
            await asyncio.to_thread(store.set_monitor_value, "last_error", "")
            consecutive_errors = 0
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.exception("Monitor cycle failed")
            consecutive_errors += 1
            delay = min(interval * (2 ** min(consecutive_errors - 1, 5)), 1800)
            try:
                await asyncio.to_thread(store.set_monitor_value, "consecutive_errors", consecutive_errors)
                await asyncio.to_thread(store.set_monitor_value, "last_error", str(exc)[:500])
            except Exception:
                log.exception("Could not update monitor state")
        await asyncio.sleep(delay)
