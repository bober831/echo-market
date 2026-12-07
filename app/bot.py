import json,os
from telegram import Update
from telegram.ext import Application,CommandHandler,ContextTypes
HELP='''Echo Market commands:
/addfilter {JSON} — add a partial filter
/filters — list your filters
/deletefilter ID — delete a filter
/pause ID and /resume ID — control a filter
/status — bot and feed status
/analytics — collected market observations

Example: /addfilter {"collection":"Example","price__max":25,"attributes.rarity":"rare"}
Operators: __min, __max, __in, __not_in, __contains, __not. Nested fields use dots.'''
def db(context): return context.application.bot_data['store']
async def start(update:Update,context:ContextTypes.DEFAULT_TYPE):
    db(context).ensure_user(update.effective_user.id); await update.message.reply_text('🎁 Echo Market\n\n'+HELP)
async def addfilter(update:Update,context:ContextTypes.DEFAULT_TYPE):
    raw=update.message.text.partition(' ')[2].strip()
    try:
        criteria=json.loads(raw)
        if not isinstance(criteria,dict) or not criteria: raise ValueError('Expected a non-empty JSON object')
        name=str(criteria.pop('name','Filter '+str(len(db(context).list_filters(update.effective_user.id))+1)))
        fid=db(context).add_filter(update.effective_user.id,name,criteria)
        await update.message.reply_text(f'✅ Filter {name} added. ID: {fid}')
    except Exception as exc: await update.message.reply_text('Could not add filter: '+str(exc))
async def filters_cmd(update:Update,context:ContextTypes.DEFAULT_TYPE):
    rows=db(context).list_filters(update.effective_user.id)
    if not rows: await update.message.reply_text('No filters yet. Use /addfilter.'); return
    lines=['Your filters:']
    for r in rows: lines.append(f"#{r['id']} {r['name']} — {'active' if r['enabled'] else 'paused'}\n{r['criteria']}")
    await update.message.reply_text('\n\n'.join(lines))
async def toggle(update,context,enabled):
    if not context.args or not context.args[0].isdigit(): await update.message.reply_text('Specify filter ID.'); return
    ok=db(context).set_filter_enabled(update.effective_user.id,int(context.args[0]),enabled)
    await update.message.reply_text('Done.' if ok else 'Filter not found.')
async def pause(update,context): await toggle(update,context,False)
async def resume(update,context): await toggle(update,context,True)
async def deletefilter(update,context):
    if not context.args or not context.args[0].isdigit(): await update.message.reply_text('Specify filter ID.'); return
    ok=db(context).delete_filter(update.effective_user.id,int(context.args[0])); await update.message.reply_text('Deleted.' if ok else 'Filter not found.')
async def status(update,context):
    await update.message.reply_text('Bot process is running. JSON feeds: '+('configured' if os.getenv('FEED_URLS','').strip() else 'not configured; no new listings can be detected yet.'))
async def analytics(update,context):
    total,priced,rows=db(context).analytics(); lines=['Market observations',f'Unique items: {total}',f'Price observations: {priced}']
    for r in rows: lines.append(f'{r[0] or "unknown currency"}: min {r[2]:g}, avg {r[3]:.2f}, max {r[4]:g} ({r[1]} records)')
    await update.message.reply_text('\n'.join(lines))
def register_handlers(app:Application):
    for name,callback in [('start',start),('help',start),('addfilter',addfilter),('filters',filters_cmd),('deletefilter',deletefilter),('pause',pause),('resume',resume),('status',status),('analytics',analytics)]: app.add_handler(CommandHandler(name,callback))
