import asyncio,json,logging,os
from app.sources import JsonFeedSource
from app.filters import matches
log=logging.getLogger(__name__)

def format_item(item):
    title=str(item.get('name') or item.get('title') or 'New matching gift')
    lines=['🎁 '+title]
    for key in ['collection','model','backdrop','symbol','price','currency']:
        if item.get(key) is not None: lines.append(f'{key}: {item[key]}')
    if item.get('url'): lines.append('Listing: '+str(item['url']))
    lines.append('Source: '+str(item.get('_source','configured feed')))
    return '\n'.join(lines)

async def monitor_loop(application,store):
    source=JsonFeedSource(); interval=max(15,int(os.getenv('POLL_INTERVAL_SECONDS','60')))
    while True:
        try:
            items=await source.fetch(); filters=store.all_enabled_filters()
            for item in items:
                key=item.get('_key')
                if not key: continue
                is_new=store.remember_item(key,item); store.record_price(key,item)
                if not is_new: continue
                for row in filters:
                    try:
                        if matches(item,json.loads(row['criteria'])):
                            await application.bot.send_message(chat_id=row['user_id'],text=format_item(item),disable_web_page_preview=True)
                    except Exception: log.exception('Filter processing failed: %s',row['id'])
        except asyncio.CancelledError: raise
        except Exception: log.exception('Monitor cycle failed')
        await asyncio.sleep(interval)
