import asyncio
import logging
import os
from dotenv import load_dotenv
from telegram.ext import Application
from app.bot import register_handlers
from app.monitor import monitor_loop
from app.storage import Store

load_dotenv()

async def main():
    token = os.getenv('BOT_TOKEN', '').strip()
    if not token:
        raise RuntimeError('BOT_TOKEN is missing; configure it in the environment.')
    logging.basicConfig(level=os.getenv('LOG_LEVEL', 'INFO').upper(), format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    store = Store(os.getenv('DATABASE_PATH', './data/echo_market.db'))
    store.initialize()
    app = Application.builder().token(token).build()
    app.bot_data['store'] = store
    register_handlers(app)
    async with app:
        await app.start()
        await app.updater.start_polling(allowed_updates=['message'])
        task = asyncio.create_task(monitor_loop(app, store))
        try:
            await asyncio.Event().wait()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await app.updater.stop()
            await app.stop()

if __name__ == '__main__':
    asyncio.run(main())
