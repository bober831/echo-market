import json
import os

from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo, Update
from telegram.ext import Application, CommandHandler, ContextTypes

from app.filters import validate_criteria

HELP = """🎁 Echo Market

/addfilter {JSON} — создать фильтр
/filters — показать ваши фильтры
/deletefilter ID — удалить фильтр
/pause ID — приостановить фильтр
/resume ID — включить фильтр
/status — состояние мониторинга
/analytics — статистика по последним ценам

Пример:
/addfilter {"collection":"Example","price__max":25}

Можно указать только нужные поля. Несколько фильтров работают независимо.

Операторы: __min, __max, __in, __not_in, __contains, __not.
Вложенные поля: attributes.rarity.
"""


def db(context):
    return context.application.bot_data["store"]


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await __import__("asyncio").to_thread(db(context).ensure_user, update.effective_user.id)
    miniapp_url = os.getenv("MINI_APP_URL", "").strip()
    if miniapp_url:
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton("⚙️ Открыть настройки фильтров", web_app=WebAppInfo(url=miniapp_url))
        ]])
        await update.message.reply_text(HELP, reply_markup=keyboard)
    else:
        await update.message.reply_text(HELP)


async def addfilter(update: Update, context: ContextTypes.DEFAULT_TYPE):
    raw = update.message.text.partition(" ")[2].strip()
    if not raw:
        await update.message.reply_text(
            'Чтобы создать фильтр, отправь JSON.\nПример: /addfilter {"collection":"Example","price__max":25}'
        )
        return
    if len(raw.encode("utf-8")) > 12000:
        await update.message.reply_text("❌ Условия фильтра превышают лимит 12000 байт.")
        return
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("Нужен JSON-объект.")
        criteria = dict(parsed)
        rows = await __import__("asyncio").to_thread(db(context).list_filters, update.effective_user.id)
        name = str(criteria.pop("name", f"Фильтр {len(rows) + 1}")).strip()[:60]
        validate_criteria(criteria)
        fid = await __import__("asyncio").to_thread(
            db(context).add_filter, update.effective_user.id, name or "Мой фильтр", criteria
        )
        await update.message.reply_text(
            f"✅ Фильтр «{name or 'Мой фильтр'}» создан. ID: {fid}\n"
            f"Условия: {json.dumps(criteria, ensure_ascii=False)}"
        )
    except json.JSONDecodeError:
        await update.message.reply_text("❌ Не удалось прочитать JSON. Проверь кавычки и скобки.")
    except (ValueError, TypeError) as exc:
        await update.message.reply_text(f"❌ {exc}")


async def filters_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    rows = await __import__("asyncio").to_thread(db(context).list_filters, update.effective_user.id)
    if not rows:
        await update.message.reply_text("Фильтров пока нет. Создай первый: /addfilter")
        return
    lines = ["🔎 Твои фильтры:"]
    for row in rows:
        state = "🟢 активен" if row["enabled"] else "⏸ на паузе"
        lines.append(f"#{row['id']} · {row['name']} · {state}\n{row['criteria']}")
    await update.message.reply_text("\n\n".join(lines))


async def toggle(update: Update, context: ContextTypes.DEFAULT_TYPE, enabled: bool):
    if not context.args or not context.args[0].isdigit():
        command = "/resume ID" if enabled else "/pause ID"
        await update.message.reply_text(f"Укажи ID фильтра: {command}\nСписок: /filters")
        return
    ok = await __import__("asyncio").to_thread(
        db(context).set_filter_enabled, update.effective_user.id, int(context.args[0]), enabled
    )
    if ok:
        await update.message.reply_text("✅ Фильтр включён." if enabled else "⏸ Фильтр приостановлен.")
    else:
        await update.message.reply_text("Фильтр с таким ID не найден. Посмотри список: /filters")


async def pause(update, context):
    await toggle(update, context, False)


async def resume(update, context):
    await toggle(update, context, True)


async def deletefilter(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args or not context.args[0].isdigit():
        await update.message.reply_text("Укажи ID: /deletefilter ID\nСписок: /filters")
        return
    ok = await __import__("asyncio").to_thread(
        db(context).delete_filter, update.effective_user.id, int(context.args[0])
    )
    await update.message.reply_text("🗑 Фильтр удалён." if ok else "Фильтр с таким ID не найден.")


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    store = db(context)
    configured = bool(os.getenv("FEED_URLS", "").strip())
    last = await __import__("asyncio").to_thread(store.get_monitor_value, "last_successful_poll", "ещё не было")
    count = await __import__("asyncio").to_thread(store.get_monitor_value, "last_item_count", "0")
    errors = await __import__("asyncio").to_thread(store.get_monitor_value, "consecutive_errors", "0")
    last_error = await __import__("asyncio").to_thread(store.get_monitor_value, "last_error", "")
    lines = [
        "📡 Состояние Echo Market",
        "Источники: " + ("настроены" if configured else "не настроены"),
        "Последний успешный опрос: " + str(last),
        "Лотов в последнем опросе: " + str(count),
        "Ошибок подряд: " + str(errors),
    ]
    if last_error:
        lines.append("Последняя ошибка: " + str(last_error)[:300])
    await update.message.reply_text("\n".join(lines))


async def analytics(update: Update, context: ContextTypes.DEFAULT_TYPE):
    total, priced, rows = await __import__("asyncio").to_thread(db(context).analytics)
    lines = ["📊 Рыночная статистика", f"Лотов в базе: {total}", f"Лотов с известной ценой: {priced}"]
    for row in rows:
        lines.append(
            f"{row[0] or 'валюта не указана'}: минимум {row[2]:g}, "
            f"средняя {row[3]:.2f}, максимум {row[4]:g} ({row[1]} лотов)"
        )
    await update.message.reply_text("\n".join(lines))


async def register_commands(app: Application):
    commands = [
        BotCommand("start", "Открыть Echo Market"),
        BotCommand("help", "Помощь"),
        BotCommand("addfilter", "Создать фильтр"),
        BotCommand("filters", "Мои фильтры"),
        BotCommand("deletefilter", "Удалить фильтр"),
        BotCommand("pause", "Приостановить фильтр"),
        BotCommand("resume", "Включить фильтр"),
        BotCommand("status", "Состояние мониторинга"),
        BotCommand("analytics", "Статистика"),
    ]
    await app.bot.set_my_commands(commands)


def register_handlers(app: Application):
    handlers = [
        ("start", start), ("help", start), ("addfilter", addfilter),
        ("filters", filters_cmd), ("deletefilter", deletefilter),
        ("pause", pause), ("resume", resume), ("status", status),
        ("analytics", analytics),
    ]
    for name, callback in handlers:
        app.add_handler(CommandHandler(name, callback))
