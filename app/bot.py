import json
import os

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from telegram.ext import Application, CommandHandler, ContextTypes

HELP = """🎁 Echo Market

/addfilter {JSON} — создать фильтр
/filters — показать ваши фильтры
/deletefilter ID — удалить фильтр
/pause ID — приостановить фильтр
/resume ID — включить фильтр
/status — состояние мониторинга
/analytics — собранная статистика

Пример:
<code>/addfilter {"collection":"Example","price__max":25}</code>

Можно указывать только нужные поля. Несколько фильтров работают независимо.

Операторы: __min, __max, __in, __not_in, __contains, __not.
Вложенные поля: attributes.rarity.
"""


def db(context):
    return context.application.bot_data["store"]


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db(context).ensure_user(update.effective_user.id)
    miniapp_url = os.getenv("MINI_APP_URL", "").strip()
    if miniapp_url:
        keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("⚙️ Открыть настройки фильтров", web_app=WebAppInfo(url=miniapp_url))]])
        await update.message.reply_text(HELP, parse_mode="HTML", reply_markup=keyboard)
    else:
        await update.message.reply_text(HELP, parse_mode="HTML")


async def addfilter(update: Update, context: ContextTypes.DEFAULT_TYPE):
    raw = update.message.text.partition(" ")[2].strip()
    if not raw:
        await update.message.reply_text(
            "Чтобы создать фильтр, отправь команду вместе с JSON.\n\n"
            'Например:\n/addfilter {"collection":"Example","price__max":25}\n\n'
            "Можно указать только один параметр или несколько. "
            "Если хочешь, создай несколько отдельных фильтров."
        )
        return

    try:
        criteria = json.loads(raw)
        if not isinstance(criteria, dict) or not criteria:
            raise ValueError("Нужен непустой JSON-объект.")
        name = str(criteria.pop("name", f"Фильтр {len(db(context).list_filters(update.effective_user.id)) + 1}"))
        if not criteria:
            raise ValueError("Добавь хотя бы одно условие фильтра.")
        fid = db(context).add_filter(update.effective_user.id, name, criteria)
        await update.message.reply_text(f"✅ Фильтр «{name}» создан. ID: {fid}\nУсловия: {json.dumps(criteria, ensure_ascii=False)}")
    except json.JSONDecodeError:
        await update.message.reply_text(
            "❌ Не удалось прочитать JSON. Проверь кавычки и скобки.\n"
            'Пример:\n/addfilter {"collection":"Example","price__max":25}'
        )
    except (ValueError, TypeError) as exc:
        await update.message.reply_text(f"❌ {exc}")


async def filters_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    rows = db(context).list_filters(update.effective_user.id)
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
        await update.message.reply_text(
            f"Укажи ID фильтра: {command}\n\nСписок твоих фильтров: /filters"
        )
        return
    ok = db(context).set_filter_enabled(update.effective_user.id, int(context.args[0]), enabled)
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
        await update.message.reply_text("Укажи ID: /deletefilter ID\nСписок фильтров: /filters")
        return
    ok = db(context).delete_filter(update.effective_user.id, int(context.args[0]))
    await update.message.reply_text("🗑 Фильтр удалён." if ok else "Фильтр с таким ID не найден.")


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    configured = bool(os.getenv("FEED_URLS", "").strip())
    message = "🟢 Бот работает."
    message += "\nИсточники JSON: подключены." if configured else "\n⚠️ Источники данных ещё не подключены. Новые подарки пока не отслеживаются."
    await update.message.reply_text(message)


async def analytics(update: Update, context: ContextTypes.DEFAULT_TYPE):
    total, priced, rows = db(context).analytics()
    lines = ["📊 Рыночная статистика", f"Уникальных предметов: {total}", f"Наблюдений с ценой: {priced}"]
    for row in rows:
        lines.append(f"{row[0] or 'валюта не указана'}: минимум {row[2]:g}, средняя {row[3]:.2f}, максимум {row[4]:g} ({row[1]} записей)")
    await update.message.reply_text("\n".join(lines))


def register_handlers(app: Application):
    handlers = [
        ("start", start), ("help", start), ("addfilter", addfilter),
        ("filters", filters_cmd), ("deletefilter", deletefilter),
        ("pause", pause), ("resume", resume), ("status", status),
        ("analytics", analytics),
    ]
    for name, callback in handlers:
        app.add_handler(CommandHandler(name, callback))
