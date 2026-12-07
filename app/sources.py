import os,hashlib,logging
from urllib.parse import urlparse
import httpx
log=logging.getLogger(__name__)

class JsonFeedSource:
    def __init__(self): self.urls=[x.strip() for x in os.getenv('FEED_URLS','').split(',') if x.strip()]
    async def fetch(self):
        found=[]
        async with httpx.AsyncClient(timeout=float(os.getenv('REQUEST_TIMEOUT_SECONDS','20')),follow_redirects=True) as client:
            for url in self.urls:
                parsed=urlparse(url)
                if parsed.scheme!='https': log.warning('Skipping non-HTTPS feed: %s',parsed.netloc); continue
                try:
                    response=await client.get(url,headers={'Accept':'application/json'}); response.raise_for_status()
                    payload=response.json(); items=payload if isinstance(payload,list) else payload.get('items',[])
                    if not isinstance(items,list): continue
                    for raw in items:
                        if not isinstance(raw,dict): continue
                        item=dict(raw); stable=item.get('id') or item.get('url') or hashlib.sha256(repr(sorted(item.items())).encode()).hexdigest()
                        item['_source']=parsed.netloc; item['_key']=parsed.netloc+':'+str(stable); found.append(item)
                except Exception: log.exception('Feed failed: %s',parsed.netloc)
        return found
