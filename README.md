# Echo Market

Telegram bot for tracking collectible-gift listings from explicitly configured JSON feeds. It supports multiple independent partial filters per user, persistent SQLite storage, duplicate suppression, notifications, and basic analytics.

## Setup
1. Create a Telegram bot with BotFather.
2. Copy .env.example to .env and set BOT_TOKEN.
3. Install dependencies: pip install -r requirements.txt
4. Run: python -m app

On Railway use start command `python -m app`. Attach a persistent volume and set DATABASE_PATH to a file inside it.

## Filters
Send /addfilter followed by a JSON object. Example:

    /addfilter {"collection":"Example","price__max":25,"model":["Blue","Gold"],"attributes.rarity":"rare"}

Supported operators: __min, __max, __in, __not_in, __contains, __not. Nested fields use dots. Filters may contain any subset of available fields, and each user may create multiple filters.

Commands: /filters, /deletefilter ID, /pause ID, /resume ID, /status, /analytics.

## Feed format
FEED_URLS is a comma-separated list of HTTPS JSON endpoints. Each endpoint returns an array or an object with an items array. Each item should have a stable id or url and may include name, collection, price, currency, model, backdrop, symbol, attributes, and url.

Only use sources whose terms permit automated polling. A Telegram available-gifts catalogue is not a complete secondary-market feed. Fragment and other marketplace adapters are not claimed to be active until their interfaces are verified. Analytics reflect only collected observations.

Never commit tokens or private credentials.