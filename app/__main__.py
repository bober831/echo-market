import asyncio
import logging
import os
from dotenv import load_dotenv
from aiohttp import web
from telegram.ext import Application
from app.bot import register_handlers, register_commands
from app.monitor import monitor_loop
from app.storage import Store
from app.web import create_web_app

load_dotenv()

async def main():
    token = os.getenv('BOT_TOKEN', '').strip()
    if not token:
        raise RuntimeError('BOT_TOKEN is missing; configure it in the environment.')
    logging.basicConfig(level=os.getenv('LOG_LEVEL', 'INFO').upper(), format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    # httpx logs full Telegram Bot API URLs, which contain the bot token.
    logging.getLogger('httpx').setLevel(logging.WARNING)
    logging.getLogger('httpcore').setLevel(logging.WARNING)
    store = Store(os.getenv('DATABASE_PATH', './data/echo_market.db'))
    store.initialize()
    app = Application.builder().token(token).build()
    app.bot_data['store'] = store
    register_handlers(app)
    runner = web.AppRunner(create_web_app(store))
    await runner.setup()
    site = web.TCPSite(runner, '0.0.0.0', int(os.getenv('PORT', '8080')))
    await site.start()
    async with app:
        await app.start()
        await register_commands(app)
        await app.updater.start_polling(allowed_updates=['message', 'callback_query'])
        task = asyncio.create_task(monitor_loop(app, store))
        try:
            await asyncio.Event().wait()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await app.updater.stop()
            await app.stop()
            await runner.cleanup()

if __name__ == '__main__':
    asyncio.run(main())
