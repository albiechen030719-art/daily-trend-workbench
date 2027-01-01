import asyncio

from app.common import count
from app.connectors.base import BaseConnector, ConnectorError, ConnectorResult, reason
from app.connectors.rss import clean_html
from app.models import Item, Source

FIREBASE="https://hacker-news.firebaseio.com/v0"


def story(data: dict) -> Item | None:
    identifier=data.get("objectID") or data.get("id")
    if not identifier or not data.get("title") or data.get("dead") or data.get("deleted"):
        return None
    return Item(title=clean_html(data["title"]),url=f"https://news.ycombinator.com/item?id={identifier}",
                external_id=str(identifier),external_url=data.get("url") or "",
                author=data.get("author") or data.get("by",""),
                published_at=data.get("created_at") or data.get("created_at_i") or data.get("time"),
                metrics={"points":count(data.get("points",data.get("score"))),
                         "comments":count(data.get("num_comments",data.get("descendants")))},
                content_snippet=clean_html(data.get("story_text") or data.get("text",""))[:3000],
                raw_payload={k:data.get(k) for k in ("objectID","id","title","url","points","score")})


class HackerNewsConnector(BaseConnector):
    mode="algolia"

    async def collect(self,source: Source) -> ConnectorResult:
        feed=source.config.get("feed","front_page")
        route="search_by_date" if feed=="show_hn" else "search"
        try:
            response=await self.request(f"https://hn.algolia.com/api/v1/{route}",
                                        params={"tags":feed,"hitsPerPage":source.limit})
            items=[item for hit in response.json()["hits"] if (item:=story(hit))]
            if not items:
                raise ConnectorError("Empty Algolia results")
            return ConnectorResult(items[:source.limit],self.mode,diagnostics={"http_status":response.status_code})
        except Exception as exc:
            cause=f"Algolia: {reason(exc)}"
        try:
            kind="showstories" if feed=="show_hn" else "topstories"
            response=await self.request(f"{FIREBASE}/{kind}.json")
            ids=response.json()[:source.limit]
            semaphore=asyncio.Semaphore(4)

            async def load(identifier):
                async with semaphore:
                    item=await self.request(f"{FIREBASE}/item/{int(identifier)}.json")
                    return story(item.json() or {})
            fetched=await asyncio.gather(*(load(i) for i in ids),return_exceptions=True)
            items=[item for item in fetched if isinstance(item,Item)]
            if not items:
                raise ConnectorError("No valid Firebase items")
            return ConnectorResult(items,"firebase_fallback","degraded",cause)
        except Exception as exc:
            return ConnectorResult([],"firebase_fallback","error",f"{cause}; Firebase: {reason(exc)}")
