import asyncio
import time
from urllib.parse import urljoin

import httpx

from app.common import count
from app.config import USER_AGENT, Settings
from app.connectors.base import BaseConnector, ConnectorError, ConnectorResult, reason
from app.connectors.rss import clean_html, read_rss
from app.models import Item, Source
from app.pipeline.normalization import canonicalize_url


def parse_listing(payload: dict) -> list[Item]:
    items=[]
    for node in payload["data"]["children"]:
        data=node["data"]
        if data.get("stickied") or data.get("over_18") or not data.get("title"):
            continue
        permalink=urljoin("https://www.reddit.com",data.get("permalink") or f"/comments/{data['id']}")
        target=data.get("url_overridden_by_dest") or data.get("url","")
        if data.get("is_self") or canonicalize_url(target)==canonicalize_url(permalink):
            target=""
        items.append(Item(title=clean_html(data["title"]),url=permalink,external_url=target,
                          external_id=str(data["id"]),author=data.get("author",""),
                          published_at=data.get("created_utc"),
                          content_snippet=clean_html(data.get("selftext",""))[:3000],
                          tags=[data["link_flair_text"]] if data.get("link_flair_text") else [],
                          metrics={"score":count(data.get("score",data.get("ups"))),
                                   "comments":count(data.get("num_comments")),
                                   "awards":count(data.get("total_awards_received"))},
                          raw_payload={k:data.get(k) for k in ("id","permalink","subreddit","url","score","num_comments")}))
    return items


class RedditConnector(BaseConnector):
    mode="public_json"

    def __init__(self,client: httpx.AsyncClient,settings: Settings):
        super().__init__(client,settings)
        self._semaphore=asyncio.Semaphore(1)
        self._token=""
        self._expires=0.0
        self._next_request=0.0

    async def _get_token(self) -> str:
        if self._token and time.monotonic()<self._expires:
            return self._token
        response=await self.request("https://www.reddit.com/api/v1/access_token",method="POST",
                    auth=(self.settings.reddit_client_id,self.settings.reddit_client_secret),
                    data={"grant_type":"client_credentials"},headers={"User-Agent":USER_AGENT},
                    follow_redirects=False)
        data=response.json()
        if not data.get("access_token"):
            raise ConnectorError("OAuth token unavailable")
        self._token=data["access_token"]
        self._expires=time.monotonic()+int(data.get("expires_in",3600))-60
        return self._token

    async def collect(self,source: Source) -> ConnectorResult:
        if source.config.get("mode")=="muse":
            return ConnectorResult([],"muse","waiting_ingest")
        async with self._semaphore:
            delay=self._next_request-time.monotonic()
            if delay>0:
                await asyncio.sleep(delay)
            try:
                return await self._collect(source)
            finally:
                self._next_request=time.monotonic()+.75

    async def _collect(self,source: Source) -> ConnectorResult:
        sub=source.config["subreddit"]
        oauth=self.settings.reddit_configured
        mode="oauth" if oauth else self.mode
        host="oauth.reddit.com" if oauth else "www.reddit.com"
        headers={"User-Agent":USER_AGENT}
        items={}
        try:
            if oauth:
                headers["Authorization"]="Bearer "+await self._get_token()
            for listing in ("hot","top"):
                params={"limit":source.limit,"raw_json":1}
                if listing=="top":
                    params["t"]="day"
                suffix="" if oauth else ".json"
                response=await self.request(f"https://{host}/r/{sub}/{listing}{suffix}",
                            params=params,headers=headers,retry_rate_limit=True)
                for item in parse_listing(response.json()):
                    items[item.external_id]=item
            if not items:
                raise ConnectorError("No usable Reddit posts")
            return ConnectorResult(list(items.values()),mode,diagnostics={"http_status":200})
        except Exception as exc:
            cause=f"{mode}: {reason(exc)}"
            if isinstance(exc,httpx.HTTPStatusError) and exc.response.status_code==401:
                self._token=""
        try:
            response=await self.request(f"https://www.reddit.com/r/{sub}/.rss",
                                        headers={"User-Agent":USER_AGENT})
            posts,info=await asyncio.to_thread(read_rss,response.content,str(response.url),source.limit)
            return ConnectorResult(posts,"rss_fallback","degraded",cause,
                                   diagnostics={"http_status":response.status_code,**info})
        except Exception as exc:
            message=f"{cause}; RSS: {reason(exc)}"
            if items:
                return ConnectorResult(list(items.values()),mode,"degraded",message)
            if not oauth:
                message+=". Configure approved Reddit OAuth credentials if available."
            return ConnectorResult([],"rss_fallback","error",message)
